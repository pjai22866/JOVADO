"""Audited raw/context adapters for the Research v2 symbol report.

Only raw provider observations cross this boundary.  The legacy Quantora
verdict, score, setup, trend, seasonality labels, and F&O conclusions are not
imported or executed here.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, time
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.fo import FoOi
from app.db.models.prices import Price
from app.db.models.sectors import Sector
from app.domains.research_v2.contracts import (
    AdjustmentMode,
    CandleState,
    CanonicalMarketSnapshot,
    ContractModel,
    DataStatus,
    MarketTimeframe,
    ProviderKind,
    TIMEFRAME_ORDER,
)
from app.domains.research_v2.delivery_volume import DeliveryObservation, DeliverySeries
from app.domains.research_v2.fno_context import (
    DerivativeInstrumentKind,
    FnoEligibility,
    FnoRawSeries,
    FuturesObservation,
    OptionObservation,
    OptionType,
)
from app.domains.research_v2.seasonality import (
    MonthCoverage,
    MonthlyReturnBasis,
    MonthlyReturnObservation,
    SeasonalitySeries,
)

IST = ZoneInfo("Asia/Kolkata")


class CompanyFacts(ContractModel):
    status: DataStatus
    provider: ProviderKind | None = None
    provider_symbol: str | None = Field(default=None, max_length=128)
    retrieved_at: datetime | None = None
    name: str | None = Field(default=None, max_length=512)
    sector: str | None = Field(default=None, max_length=256)
    industry: str | None = Field(default=None, max_length=256)
    market_cap: int | None = Field(default=None, ge=0)
    trailing_pe: Decimal | None = None
    price_to_book: Decimal | None = None
    dividend_yield: Decimal | None = None
    beta: Decimal | None = None
    business_summary: str | None = None
    website: str | None = None
    forward_pe: Decimal | None = None
    peg_ratio: Decimal | None = None
    enterprise_to_ebitda: Decimal | None = None
    price_to_sales: Decimal | None = None
    return_on_assets: Decimal | None = None
    return_on_equity: Decimal | None = None
    debt_to_equity: Decimal | None = None
    revenue_growth: Decimal | None = None
    earnings_growth: Decimal | None = None
    operating_cash_flow: Decimal | None = None
    free_cash_flow: Decimal | None = None
    financial_period_end: date | None = None
    reason: str | None = None
    quality_flags: tuple[str, ...] = ()


class SupplementalSourceStatus(ContractModel):
    name: str = Field(min_length=1, max_length=64)
    status: DataStatus
    provider: ProviderKind | None = None
    data_through: date | None = None
    retrieved_at: datetime | None = None
    source_detail: str = Field(min_length=1, max_length=256)
    reason: str | None = None
    quality_flags: tuple[str, ...] = ()


class SupplementalResearchView(ContractModel):
    company: CompanyFacts
    sources: tuple[SupplementalSourceStatus, ...]


class AcquiredSupplementalContext(ContractModel):
    company: CompanyFacts
    delivery: DeliverySeries
    seasonality: SeasonalitySeries
    derivatives: FnoRawSeries
    sources: tuple[SupplementalSourceStatus, ...]

    def response_view(self) -> SupplementalResearchView:
        return SupplementalResearchView(company=self.company, sources=self.sources)


class CompanyProfileClient(Protocol):
    def fetch(self, symbol: str) -> CompanyFacts: ...


class YahooFinanceCompanyProfileClient:
    """Request-time company enrichment with identity checks and a short TTL."""

    def fetch(self, symbol: str) -> CompanyFacts:
        now = datetime.now(tz=UTC)
        cache_bucket = int(now.timestamp() // (30 * 60))
        return _cached_yahoo_company_facts(symbol.strip().upper(), cache_bucket)


@lru_cache(maxsize=512)
def _cached_yahoo_company_facts(symbol: str, _cache_bucket: int) -> CompanyFacts:
    # The time bucket makes this a real process-local 30-minute cache while
    # retaining an explicit provider retrieval timestamp in the response.
    now = datetime.now(tz=UTC)
    provider_symbol = f"{symbol}.NS"
    try:
        import yfinance as yf

        info: dict[str, Any] = yf.Ticker(provider_symbol).get_info()
    except Exception as exc:
        return CompanyFacts(
            status=DataStatus.UNAVAILABLE,
            provider=ProviderKind.YAHOO,
            provider_symbol=provider_symbol,
            retrieved_at=now,
            reason=f"Yahoo company profile unavailable ({type(exc).__name__})",
            quality_flags=("request_time_enrichment", "non_exchange_fundamentals_source"),
        )

    return parse_yahoo_company_facts(info, symbol, now)


def parse_yahoo_company_facts(info: dict[str, Any], symbol: str, now: datetime) -> CompanyFacts:
    """Shared identity-checked parser for persisted financial captures and live enrichment."""
    provider_symbol = f"{symbol}.NS"
    returned_symbol = str(info.get("symbol") or "").upper()
    exchange = str(info.get("exchange") or "").upper()
    quote_type = str(info.get("quoteType") or "").upper()
    if returned_symbol != provider_symbol or exchange not in {"NSI", "NSE"} or quote_type != "EQUITY":
        return CompanyFacts(
            status=DataStatus.INVALID,
            provider=ProviderKind.YAHOO,
            provider_symbol=provider_symbol,
            retrieved_at=now,
            reason="Yahoo company profile identity did not match the requested NSE equity",
            quality_flags=("provider_identity_mismatch", "non_exchange_fundamentals_source"),
        )

    def decimal_value(key: str) -> Decimal | None:
        value = info.get(key)
        try:
            parsed = None if value is None else Decimal(str(value))
            return parsed if parsed is not None and parsed.is_finite() else None
        except InvalidOperation:
            return None

    market_cap_raw = info.get("marketCap")
    market_cap = int(market_cap_raw) if market_cap_raw is not None else None
    present = any(
        info.get(key) is not None
        for key in ("longName", "sector", "industry", "marketCap", "trailingPE")
    )
    return CompanyFacts(
        status=DataStatus.READY if present else DataStatus.UNAVAILABLE,
        provider=ProviderKind.YAHOO,
        provider_symbol=provider_symbol,
        retrieved_at=now,
        name=info.get("longName"),
        sector=info.get("sector"),
        industry=info.get("industry"),
        market_cap=market_cap,
        trailing_pe=decimal_value("trailingPE"),
        price_to_book=decimal_value("priceToBook"),
        dividend_yield=decimal_value("dividendYield"),
        beta=decimal_value("beta"),
        business_summary=info.get("longBusinessSummary"),
        website=info.get("website"),
        forward_pe=decimal_value("forwardPE"),
        peg_ratio=decimal_value("trailingPegRatio"),
        enterprise_to_ebitda=decimal_value("enterpriseToEbitda"),
        price_to_sales=decimal_value("priceToSalesTrailing12Months"),
        return_on_assets=decimal_value("returnOnAssets"),
        return_on_equity=decimal_value("returnOnEquity"),
        debt_to_equity=decimal_value("debtToEquity") / 100 if decimal_value("debtToEquity") is not None else None,
        revenue_growth=decimal_value("revenueGrowth"),
        earnings_growth=decimal_value("earningsGrowth"),
        operating_cash_flow=decimal_value("operatingCashflow"),
        free_cash_flow=decimal_value("freeCashflow"),
        financial_period_end=datetime.fromtimestamp(info["mostRecentQuarter"], tz=UTC).date() if info.get("mostRecentQuarter") else None,
        reason=None if present else "Yahoo returned no usable company facts",
        quality_flags=("request_time_enrichment", "non_exchange_fundamentals_source"),
    )


def _daily_frame(snapshot: CanonicalMarketSnapshot):
    return snapshot.timeframes[TIMEFRAME_ORDER.index(MarketTimeframe.DAILY)]


def _empty_delivery(snapshot: CanonicalMarketSnapshot, now: datetime, status: DataStatus, reason: str) -> DeliverySeries:
    return DeliverySeries(
        instrument_id=snapshot.instrument.instrument_id,
        status=status,
        retrieved_at=now,
        reason=reason,
        quality_flags=("postgres_nse_delivery_bridge",),
    )


def _build_delivery(snapshot: CanonicalMarketSnapshot, db: Session, now: datetime) -> DeliverySeries:
    daily = _daily_frame(snapshot)
    if not daily.confirmed_candles:
        return _empty_delivery(snapshot, now, DataStatus.UNAVAILABLE, "canonical Daily candles are unavailable for alignment")
    first_date = daily.confirmed_candles[max(0, len(daily.confirmed_candles) - 260)].trading_date
    rows = db.execute(
        select(Price.date, Price.volume, Price.deliv_pct, Price.deliv_qty, Price.series)
        .where(
            Price.symbol == snapshot.instrument.trading_symbol,
            Price.date >= first_date,
            Price.date <= daily.confirmed_candles[-1].trading_date,
            Price.volume.is_not(None),
        )
        .order_by(Price.date)
    ).all()
    if not rows:
        return _empty_delivery(snapshot, now, DataStatus.UNAVAILABLE, "no NSE delivery rows are present in PostgreSQL")

    settlement = {"settlement_series": getattr(rows[-1], "series", None), "settlement_as_of": rows[-1].date}
    by_date = {candle.trading_date: candle for candle in daily.confirmed_candles}
    observations = tuple(
        DeliveryObservation(
            daily_candle_id=by_date[row.date].candle_id,
            trading_date=row.date,
            confirmed_at=by_date[row.date].end_at,
            traded_quantity=int(row.volume),
            delivery_pct=Decimal(str(row.deliv_pct)),
            deliverable_quantity=getattr(row,"deliv_qty",None),
            settlement_series=getattr(row,"series",None),
            provider=ProviderKind.NSE,
        )
        for row in rows
        if row.date in by_date and row.volume is not None and int(row.volume) > 0 and row.deliv_pct is not None
    )
    if not observations:
        return DeliverySeries(instrument_id=snapshot.instrument.instrument_id, status=DataStatus.UNAVAILABLE, retrieved_at=now, reason="NSE delivery quantity/percentage is not published for aligned Daily candles.", quality_flags=("postgres_nse_delivery_bridge",), **settlement)
    expected = daily.confirmed_candles[-1].trading_date
    latest = observations[-1].trading_date
    if latest != expected:
        return DeliverySeries(
            instrument_id=snapshot.instrument.instrument_id,
            status=DataStatus.STALE,
            retrieved_at=now,
            observations=observations,
            **settlement,
            reason=f"NSE delivery data through {latest.isoformat()}; latest confirmed Daily candle is {expected.isoformat()}",
            quality_flags=("postgres_nse_delivery_bridge", "source_rows_lack_original_retrieval_timestamp"),
        )
    return DeliverySeries(
        instrument_id=snapshot.instrument.instrument_id,
        status=DataStatus.READY,
        retrieved_at=now,
        observations=observations,
        **settlement,
        quality_flags=("postgres_nse_delivery_bridge", "source_rows_lack_original_retrieval_timestamp"),
    )


def _build_seasonality(snapshot: CanonicalMarketSnapshot) -> SeasonalitySeries:
    daily = _daily_frame(snapshot)
    provider = daily.source.provider if daily.source is not None else ProviderKind.IMPORTED
    retrieved_at = daily.source.retrieved_at if daily.source is not None else snapshot.as_of
    grouped: dict[tuple[int, int], list] = defaultdict(list)
    for candle in daily.confirmed_candles:
        grouped[(candle.trading_date.year, candle.trading_date.month)].append(candle)
    months = sorted(grouped)
    observations: list[MonthlyReturnObservation] = []
    current_period = (snapshot.as_of.astimezone(IST).year, snapshot.as_of.astimezone(IST).month)
    for index in range(1, len(months)):
        year, month = months[index]
        if (year, month) >= current_period:
            continue
        previous = grouped[months[index - 1]][-1]
        current = grouped[(year, month)]
        value = (current[-1].close / previous.close - Decimal("1")) * Decimal("100")
        observations.append(
            MonthlyReturnObservation(
                year=year,
                month=month,
                return_pct=value,
                state=CandleState.CONFIRMED,
                observed_at=current[-1].end_at,
                completion_ratio=Decimal("1"),
                first_session_date=current[0].trading_date,
                last_session_date=current[-1].trading_date,
                coverage=MonthCoverage.FULL_TRADING_MONTH,
            )
        )
    if not observations:
        return SeasonalitySeries(
            instrument_id=snapshot.instrument.instrument_id,
            status=DataStatus.INSUFFICIENT_DATA,
            provider=provider,
            retrieved_at=retrieved_at,
            adjustment_mode=daily.source.adjustment_mode if daily.source else AdjustmentMode.UNKNOWN,
            return_basis=MonthlyReturnBasis.PREVIOUS_MONTH_CLOSE_TO_MONTH_END_CLOSE,
            reason="fewer than two completed calendar months are available",
            quality_flags=("derived_from_canonical_confirmed_daily_closes",),
        )
    return SeasonalitySeries(
        instrument_id=snapshot.instrument.instrument_id,
        status=DataStatus.READY,
        provider=provider,
        retrieved_at=retrieved_at,
        adjustment_mode=daily.source.adjustment_mode if daily.source else AdjustmentMode.UNKNOWN,
        return_basis=MonthlyReturnBasis.PREVIOUS_MONTH_CLOSE_TO_MONTH_END_CLOSE,
        observations=tuple(observations),
        quality_flags=("derived_from_canonical_confirmed_daily_closes", "first_available_month_excluded_as_partial"),
    )


def _empty_fno(
    snapshot: CanonicalMarketSnapshot,
    now: datetime,
    *,
    eligibility: FnoEligibility,
    status: DataStatus,
    reason: str,
    flags: tuple[str, ...] = (),
) -> FnoRawSeries:
    return FnoRawSeries(
        underlying_instrument_id=snapshot.instrument.instrument_id,
        eligibility=eligibility,
        status=status,
        provider=ProviderKind.NSE,
        retrieved_at=now,
        reason=reason,
        quality_flags=flags,
    )


def _build_fno(
    snapshot: CanonicalMarketSnapshot,
    db: Session,
    now: datetime,
    eligible_symbols: set[str] | None,
) -> tuple[FnoRawSeries, date | None]:
    symbol = snapshot.instrument.trading_symbol
    if eligible_symbols is not None and symbol not in eligible_symbols:
        return _empty_fno(
            snapshot,
            now,
            eligibility=FnoEligibility.NOT_ELIGIBLE,
            status=DataStatus.UNAVAILABLE,
            reason="symbol is not in the current Upstox NSE F&O BOD universe",
            flags=("eligibility_verified_from_upstox_bod_master",),
        ), None

    latest = db.execute(select(func.max(FoOi.date)).where(FoOi.symbol == symbol)).scalar_one_or_none()
    eligibility = FnoEligibility.ELIGIBLE if eligible_symbols is not None else FnoEligibility.UNKNOWN
    if latest is None:
        return _empty_fno(
            snapshot,
            now,
            eligibility=eligibility,
            status=DataStatus.UNAVAILABLE,
            reason="no NSE F&O bhavcopy rows are present in PostgreSQL",
            flags=(("eligibility_verified_from_upstox_bod_master",) if eligible_symbols is not None else ("fno_eligibility_unverified",)),
        ), None

    daily = _daily_frame(snapshot)
    expected = daily.confirmed_candles[-1].trading_date if daily.confirmed_candles else snapshot.exchange_session_date
    series_status = DataStatus.READY
    series_reason = None
    if latest < expected:
        series_status = DataStatus.STALE
        series_reason = f"NSE F&O bhavcopy data through {latest.isoformat()}; latest confirmed cash session is {expected.isoformat()}"
    if latest > expected:
        return _empty_fno(
            snapshot,
            now,
            eligibility=eligibility,
            status=DataStatus.INVALID,
            reason=f"NSE F&O bhavcopy date {latest.isoformat()} is ahead of latest confirmed cash session {expected.isoformat()}",
            flags=("nse_fo_bhavcopy_postgres_bridge", "cash_derivatives_date_mismatch"),
        ), latest

    dates = tuple(
        db.execute(
            select(FoOi.date)
            .where(FoOi.symbol == symbol, FoOi.date <= latest)
            .distinct()
            .order_by(FoOi.date.desc())
            .limit(12)
        ).scalars()
    )
    rows = db.execute(
        select(FoOi)
        .where(FoOi.symbol == symbol, FoOi.date.in_(dates))
        .order_by(FoOi.date, FoOi.instrument, FoOi.expiry, FoOi.strike, FoOi.option_type)
    ).scalars()
    closes = {candle.trading_date: candle.close for candle in daily.confirmed_candles}
    futures: list[FuturesObservation] = []
    options: list[OptionObservation] = []
    skipped_missing_spot = 0
    for row in rows:
        spot = closes.get(row.date)
        if spot is None or row.oi is None:
            skipped_missing_spot += 1
            continue
        observed_at = datetime.combine(row.date, time(18, 0), tzinfo=IST)
        if row.instrument in {"STF", "FUTSTK", "IDF", "FUTIDX"} and row.close is not None:
            kind = DerivativeInstrumentKind.INDEX_FUTURE if row.instrument in {"IDF", "FUTIDX"} else DerivativeInstrumentKind.STOCK_FUTURE
            futures.append(
                FuturesObservation(
                    contract_id=f"NSE:{row.instrument}:{symbol}:{row.expiry.isoformat()}",
                    instrument_kind=kind,
                    trading_date=row.date,
                    expiry=row.expiry,
                    state=CandleState.CONFIRMED,
                    observed_at=observed_at,
                    futures_price=Decimal(str(row.close)),
                    spot_price=spot,
                    open_interest=int(row.oi),
                    volume=None if row.volume is None else int(row.volume),
                    completion_ratio=Decimal("1"),
                )
            )
        elif row.instrument in {"STO", "OPTSTK", "IDO", "OPTIDX"} and row.strike is not None and row.option_type in {"CE", "PE"}:
            kind = DerivativeInstrumentKind.INDEX_OPTION if row.instrument in {"IDO", "OPTIDX"} else DerivativeInstrumentKind.STOCK_OPTION
            option_type = OptionType.CALL if row.option_type == "CE" else OptionType.PUT
            options.append(
                OptionObservation(
                    contract_id=f"NSE:{row.instrument}:{symbol}:{row.expiry.isoformat()}:{row.strike}:{row.option_type}",
                    instrument_kind=kind,
                    trading_date=row.date,
                    expiry=row.expiry,
                    strike=Decimal(str(row.strike)),
                    option_type=option_type,
                    state=CandleState.CONFIRMED,
                    observed_at=observed_at,
                    open_interest=int(row.oi),
                    spot_price=spot,
                    volume=None if row.volume is None else int(row.volume),
                    last_price=None if row.close is None else Decimal(str(row.close)),
                    completion_ratio=Decimal("1"),
                )
            )
    flags = ["nse_fo_bhavcopy_postgres_bridge", "eligibility_verified_from_upstox_bod_master", "source_rows_lack_original_retrieval_timestamp"]
    if skipped_missing_spot:
        flags.append(f"rows_without_aligned_spot_excluded:{skipped_missing_spot}")
    if not futures and not options:
        return _empty_fno(
            snapshot,
            now,
            eligibility=eligibility,
            status=DataStatus.INSUFFICIENT_DATA,
            reason="F&O rows exist but none align with canonical Daily spot history",
            flags=tuple(flags),
        ), latest
    futures.sort(key=lambda item: (item.observed_at, item.contract_id))
    options.sort(key=lambda item: (item.observed_at, item.contract_id))
    return FnoRawSeries(
        underlying_instrument_id=snapshot.instrument.instrument_id,
        eligibility=eligibility,
        status=series_status,
        provider=ProviderKind.NSE,
        retrieved_at=now,
        futures=tuple(futures),
        options=tuple(options),
        quality_flags=tuple(flags),
        reason=series_reason,
    ), latest


class PostgresSupplementalResearchService:
    @property
    def context_session(self):
        """Shared read boundary for optional sector/breadth context."""
        return self._db

    def __init__(
        self,
        db: Session,
        *,
        company_client: CompanyProfileClient | None = None,
        eligible_symbols: set[str] | None = None,
    ):
        self._db = db
        self._company_client = company_client or YahooFinanceCompanyProfileClient()
        self._eligible_symbols = eligible_symbols

    def acquire(self, *, snapshot: CanonicalMarketSnapshot) -> AcquiredSupplementalContext:
        now = datetime.now(tz=UTC)
        company = self._company_client.fetch(snapshot.instrument.trading_symbol)
        if company.sector is None or company.industry is None:
            fallback = self._db.get(Sector, snapshot.instrument.trading_symbol)
            if fallback is not None and (fallback.sector is not None or fallback.industry is not None):
                company = company.model_copy(
                    update={
                        "status": company.status if company.status == DataStatus.READY else DataStatus.STALE,
                        "provider": company.provider if company.status == DataStatus.READY else ProviderKind.IMPORTED,
                        "sector": company.sector or fallback.sector,
                        "industry": company.industry or fallback.industry,
                        "reason": company.reason
                        if company.status == DataStatus.READY
                        else "Only imported sector/industry fallback is available; company fundamentals are unavailable",
                        "quality_flags": company.quality_flags
                        + ("legacy_yahoo_sector_cache_no_source_timestamp",),
                    }
                )
        try:
            delivery = _build_delivery(snapshot, self._db, now)
        except Exception as exc:
            delivery = _empty_delivery(snapshot, now, DataStatus.UNAVAILABLE, f"delivery adapter failed ({type(exc).__name__})")
        seasonality = _build_seasonality(snapshot)
        try:
            derivatives, fno_through = _build_fno(snapshot, self._db, now, self._eligible_symbols)
        except Exception as exc:
            derivatives = _empty_fno(
                snapshot,
                now,
                eligibility=FnoEligibility.UNKNOWN,
                status=DataStatus.UNAVAILABLE,
                reason=f"F&O adapter failed ({type(exc).__name__})",
                flags=("fno_eligibility_unverified",),
            )
            fno_through = None

        delivery_through = delivery.observations[-1].trading_date if delivery.observations else None
        seasonality_through = max(((row.year, row.month) for row in seasonality.observations), default=None)
        seasonality_date = date(seasonality_through[0], seasonality_through[1], 1) if seasonality_through else None
        sources = (
            SupplementalSourceStatus(
                name="COMPANY_FACTS",
                status=company.status,
                provider=company.provider,
                retrieved_at=company.retrieved_at,
                source_detail=(
                    "Yahoo Finance company profile via yfinance; imported legacy sector fallback when flagged"
                    if "legacy_yahoo_sector_cache_no_source_timestamp" in company.quality_flags
                    else "Yahoo Finance company profile via yfinance"
                ),
                reason=company.reason,
                quality_flags=company.quality_flags,
            ),
            SupplementalSourceStatus(
                name="DELIVERY",
                status=delivery.status,
                provider=ProviderKind.NSE,
                data_through=delivery_through,
                retrieved_at=delivery.retrieved_at,
                source_detail="NSE full bhavcopy/security deliverable data imported into PostgreSQL",
                reason=delivery.reason,
                quality_flags=delivery.quality_flags,
            ),
            SupplementalSourceStatus(
                name="SEASONALITY",
                status=seasonality.status,
                provider=seasonality.provider,
                data_through=seasonality_date,
                retrieved_at=seasonality.retrieved_at,
                source_detail="returns derived from canonical confirmed Daily closes",
                reason=seasonality.reason,
                quality_flags=seasonality.quality_flags,
            ),
            SupplementalSourceStatus(
                name="FNO",
                status=derivatives.status,
                provider=ProviderKind.NSE,
                data_through=fno_through,
                retrieved_at=derivatives.retrieved_at,
                source_detail="NSE F&O bhavcopy imported into PostgreSQL; eligibility from Upstox BOD master",
                reason=derivatives.reason,
                quality_flags=derivatives.quality_flags,
            ),
        )
        return AcquiredSupplementalContext(
            company=company,
            delivery=delivery,
            seasonality=seasonality,
            derivatives=derivatives,
            sources=sources,
        )
