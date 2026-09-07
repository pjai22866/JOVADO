from __future__ import annotations

from enum import StrEnum
from typing import Mapping, Protocol

from app.domains.chart_intelligence.contracts import (
    CandleSeries,
    ContractModel,
    GatewayResult,
    MarketDataRequest,
    ProviderAttempt,
    ProviderKind,
    ProviderRole,
    SeriesStatus,
    Timeframe,
    TIMEFRAME_ORDER,
)
from app.domains.chart_intelligence.rules import PROVIDER_POLICY_VERSION, TREND_WINDOWS


class ProviderConnectionState(StrEnum):
    NOT_CONFIGURED = "not_configured"
    CONFIGURED_UNVERIFIED = "configured_unverified"
    CODE_AVAILABLE_UNVERIFIED = "code_available_unverified"


class ProviderAdapter(Protocol):
    """Provider implementations normalize responses before crossing this boundary."""

    provider: ProviderKind

    def fetch_closed_series(self, request: MarketDataRequest) -> CandleSeries:
        """Return canonical closed candles or an explicit unavailable state."""


class ProviderSelection(ContractModel):
    provider: ProviderKind
    role: ProviderRole


TIMEFRAME_PROVIDER_POLICY: dict[Timeframe, tuple[ProviderSelection, ...]] = {
    Timeframe.FIFTEEN_MINUTES: (
        ProviderSelection(provider=ProviderKind.UPSTOX, role=ProviderRole.PRIMARY),
        ProviderSelection(provider=ProviderKind.QUANTORA_DB, role=ProviderRole.SECONDARY),
        ProviderSelection(provider=ProviderKind.YAHOO, role=ProviderRole.FALLBACK),
    ),
    Timeframe.HOURLY: (
        ProviderSelection(provider=ProviderKind.UPSTOX, role=ProviderRole.PRIMARY),
        ProviderSelection(provider=ProviderKind.QUANTORA_DB, role=ProviderRole.SECONDARY),
        ProviderSelection(provider=ProviderKind.YAHOO, role=ProviderRole.FALLBACK),
    ),
    Timeframe.DAILY: (
        ProviderSelection(provider=ProviderKind.QUANTORA_DB, role=ProviderRole.PRIMARY),
        ProviderSelection(provider=ProviderKind.UPSTOX, role=ProviderRole.SECONDARY),
        ProviderSelection(provider=ProviderKind.NSE, role=ProviderRole.ENRICHMENT),
        ProviderSelection(provider=ProviderKind.YAHOO, role=ProviderRole.FALLBACK),
    ),
    Timeframe.WEEKLY: (
        ProviderSelection(provider=ProviderKind.QUANTORA_DB, role=ProviderRole.PRIMARY),
        ProviderSelection(provider=ProviderKind.UPSTOX, role=ProviderRole.SECONDARY),
        ProviderSelection(provider=ProviderKind.NSE, role=ProviderRole.ENRICHMENT),
        ProviderSelection(provider=ProviderKind.YAHOO, role=ProviderRole.FALLBACK),
    ),
    Timeframe.MONTHLY: (
        ProviderSelection(provider=ProviderKind.QUANTORA_DB, role=ProviderRole.PRIMARY),
        ProviderSelection(provider=ProviderKind.UPSTOX, role=ProviderRole.SECONDARY),
        ProviderSelection(provider=ProviderKind.NSE, role=ProviderRole.ENRICHMENT),
        ProviderSelection(provider=ProviderKind.YAHOO, role=ProviderRole.FALLBACK),
    ),
}


class ProviderCapability(ContractModel):
    provider: ProviderKind
    connection_state: ProviderConnectionState
    purpose: str
    credentials_required: bool


class TimeframePolicy(ContractModel):
    timeframe: Timeframe
    minimum_bars: int
    providers: tuple[ProviderSelection, ...]
    closed_candles_required: bool = True


class ChartIntelligenceConfig(ContractModel):
    provider_policy_version: str
    live_analysis_enabled: bool
    provider_calls_performed: bool
    message: str
    timeframes: tuple[TimeframePolicy, ...]
    providers: tuple[ProviderCapability, ...]


def build_config_snapshot(
    *,
    upstox_configured: bool,
    database_configured: bool,
    live_analysis_enabled: bool = False,
) -> ChartIntelligenceConfig:
    """Describe configuration without connecting to a provider or database."""

    return ChartIntelligenceConfig(
        provider_policy_version=PROVIDER_POLICY_VERSION,
        live_analysis_enabled=live_analysis_enabled,
        provider_calls_performed=False,
        message=(
            "Credential-safe Upstox live analysis is enabled."
            if live_analysis_enabled
            else "Live analysis requires a configured Upstox access token."
        ),
        timeframes=tuple(
            TimeframePolicy(
                timeframe=timeframe,
                minimum_bars=TREND_WINDOWS[timeframe].minimum_bars,
                providers=TIMEFRAME_PROVIDER_POLICY[timeframe],
            )
            for timeframe in TIMEFRAME_ORDER
        ),
        providers=(
            ProviderCapability(
                provider=ProviderKind.UPSTOX,
                connection_state=(
                    ProviderConnectionState.CONFIGURED_UNVERIFIED
                    if upstox_configured
                    else ProviderConnectionState.NOT_CONFIGURED
                ),
                purpose="Primary 15m/1H closed candles and live-market observations",
                credentials_required=True,
            ),
            ProviderCapability(
                provider=ProviderKind.QUANTORA_DB,
                connection_state=(
                    ProviderConnectionState.CONFIGURED_UNVERIFIED
                    if database_configured
                    else ProviderConnectionState.NOT_CONFIGURED
                ),
                purpose="Primary Daily+ history and secondary stored intraday candles",
                credentials_required=True,
            ),
            ProviderCapability(
                provider=ProviderKind.NSE,
                connection_state=ProviderConnectionState.CODE_AVAILABLE_UNVERIFIED,
                purpose="India-market reference and Daily+ enrichment",
                credentials_required=False,
            ),
            ProviderCapability(
                provider=ProviderKind.YAHOO,
                connection_state=ProviderConnectionState.CODE_AVAILABLE_UNVERIFIED,
                purpose="Fallback and enrichment only; never silent primary data",
                credentials_required=False,
            ),
        ),
    )


class DataGateway:
    """Resolve a timeframe through the pinned provider order.

    The gateway never imports a provider SDK. Concrete adapters own provider
    calls and must return canonical, closed-only CandleSeries values.
    """

    def __init__(self, adapters: Mapping[ProviderKind, ProviderAdapter]):
        self._adapters = dict(adapters)

    def fetch_closed_series(self, request: MarketDataRequest) -> GatewayResult:
        attempts: list[ProviderAttempt] = []
        for selection in TIMEFRAME_PROVIDER_POLICY[request.timeframe]:
            adapter = self._adapters.get(selection.provider)
            if adapter is None:
                attempts.append(
                    ProviderAttempt(
                        provider=selection.provider,
                        role=selection.role,
                        status=SeriesStatus.UNAVAILABLE,
                        reason="adapter_not_configured",
                    )
                )
                continue
            try:
                series = adapter.fetch_closed_series(request)
            except Exception as exc:  # adapter errors become safe typed evidence
                attempts.append(
                    ProviderAttempt(
                        provider=selection.provider,
                        role=selection.role,
                        status=SeriesStatus.UNAVAILABLE,
                        reason=f"adapter_error:{type(exc).__name__}",
                    )
                )
                continue
            if series.timeframe != request.timeframe:
                attempts.append(
                    ProviderAttempt(
                        provider=selection.provider,
                        role=selection.role,
                        status=SeriesStatus.INVALID,
                        reason="timeframe_mismatch",
                    )
                )
                continue
            if series.status == SeriesStatus.READY and series.provider != selection.provider:
                attempts.append(
                    ProviderAttempt(
                        provider=selection.provider,
                        role=selection.role,
                        status=SeriesStatus.INVALID,
                        reason="provider_identity_mismatch",
                    )
                )
                continue
            if series.status == SeriesStatus.READY and len(series.candles) < request.minimum_bars:
                attempts.append(
                    ProviderAttempt(
                        provider=selection.provider,
                        role=selection.role,
                        status=SeriesStatus.INVALID,
                        reason="insufficient_closed_bars",
                    )
                )
                continue
            attempts.append(
                ProviderAttempt(
                    provider=selection.provider,
                    role=selection.role,
                    status=series.status,
                    reason=series.reason or series.status.value,
                )
            )
            if series.status == SeriesStatus.READY:
                return GatewayResult(series=series, attempts=tuple(attempts))

        return GatewayResult(
            series=CandleSeries(
                timeframe=request.timeframe,
                status=SeriesStatus.UNAVAILABLE,
                reason="no_provider_returned_a_verified_closed_series",
            ),
            attempts=tuple(attempts),
        )
