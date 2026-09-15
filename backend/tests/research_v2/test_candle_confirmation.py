from decimal import Decimal
from pathlib import Path

import pytest
import app.domains.research_v2.candle_confirmation as confirmation_module
from fastapi.testclient import TestClient

from app.domains.research_v2.candle_confirmation import (
    ConfirmationStatus,
    DivergenceType,
    MotherBarCharacter,
    SupportQuality,
    analyze_candle_confirmation,
    detect_rsi_divergences,
)
from app.domains.research_v2.candle_formations import analyze_candle_formations
from app.domains.research_v2.contracts import MarketTimeframe, TIMEFRAME_ORDER
from app.domains.research_v2.snapshot import build_canonical_snapshot
from app.main import app
from tests.research_v2.helpers import snapshot


BASE = [
    120, 118, 116, 114, 112, 110, 108, 106, 104, 102, 100, 98, 96, 94,
    90, 94, 98, 102, 104, 103, 102, 101, 100, 99, 98, 97, 96, 95, 94, 92,
    94, 93, 94, 95, 96,
]


def _support_compression_snapshot(*, breakout: str | None = None, failure: bool = False):
    base = snapshot({timeframe: BASE for timeframe in TIMEFRAME_ORDER})
    frames = []
    for item in base.timeframes:
        candles = list(item.confirmed_candles)
        if item.timeframe == MarketTimeframe.HOURLY:
            candles[30] = candles[30].model_copy(
                update={"open": Decimal("90"), "high": Decimal("96"), "low": Decimal("88"), "close": Decimal("94")}
            )
            candles[31] = candles[31].model_copy(
                update={"open": Decimal("94"), "high": Decimal("95"), "low": Decimal("91"), "close": Decimal("93")}
            )
            candles[32] = candles[32].model_copy(
                update={"open": Decimal("93"), "high": Decimal("94.5"), "low": Decimal("92"), "close": Decimal("94")}
            )
            candles[33] = candles[33].model_copy(
                update={"open": Decimal("94"), "high": Decimal("95.2"), "low": Decimal("92.5"), "close": Decimal("95")}
            )
            if breakout is None and not failure:
                candles[34] = candles[34].model_copy(
                    update={"open": Decimal("95"), "high": Decimal("95.3"), "low": Decimal("93"), "close": Decimal("94.5")}
                )
            if breakout is not None:
                candles[34] = candles[34].model_copy(
                    update={
                        "open": Decimal("95"),
                        "high": Decimal(str(Decimal(breakout) + Decimal("0.5"))),
                        "low": Decimal("94"),
                        "close": Decimal(breakout),
                    }
                )
            if failure:
                candles[34] = candles[34].model_copy(
                    update={"open": Decimal("94"), "high": Decimal("94.5"), "low": Decimal("86"), "close": Decimal("87")}
                )
        frames.append(item.model_copy(update={"confirmed_candles": tuple(candles)}))
    return build_canonical_snapshot(
        instrument=base.instrument,
        as_of=base.as_of,
        exchange_session_date=base.exchange_session_date,
        timeframes=frames,
    )


def _hourly_setup(report):
    return next(
        setup
        for setup in report.timeframes[3].support_compressions
        if setup.mother_index == 30
    )


def test_regular_bullish_divergence_uses_confirmed_price_and_rsi_pivots() -> None:
    canonical = _support_compression_snapshot()
    divergences = detect_rsi_divergences(canonical.timeframes[3])
    divergence = next(item for item in divergences if item.current_index == 30)

    assert divergence.kind == DivergenceType.REGULAR_BULLISH
    assert divergence.current_price < divergence.previous_price
    assert divergence.current_rsi14 > divergence.previous_rsi14
    assert divergence.confirmed_at == canonical.timeframes[3].confirmed_candles[32].end_at
    assert not divergence.decision_eligible


def test_strong_support_compression_waits_for_confirmed_close_activation() -> None:
    report = analyze_candle_confirmation(_support_compression_snapshot())
    setup = _hourly_setup(report)

    assert setup.status == ConfirmationStatus.TRIGGER_PENDING
    assert setup.support_quality == SupportQuality.STRONG
    assert setup.mother_character == MotherBarCharacter.REJECTION_MOTHER
    assert setup.rsi_divergence is not None
    assert not setup.missing_requirements
    assert setup.early_activation_close < setup.strong_activation_close
    assert setup.structural_invalidation_close is not None
    assert not setup.decision_eligible


def test_close_above_inside_cluster_activates_but_mother_high_is_stronger() -> None:
    report = analyze_candle_confirmation(_support_compression_snapshot(breakout="95.8"))
    setup = _hourly_setup(report)
    assert setup.status == ConfirmationStatus.ACTIVATED
    assert setup.activated_at is not None

    strong_report = analyze_candle_confirmation(_support_compression_snapshot(breakout="97"))
    strong = _hourly_setup(strong_report)
    assert strong.status == ConfirmationStatus.CONFIRMED
    assert strong.activated_at is not None


def test_confirmed_close_below_mother_invalidation_fails_setup() -> None:
    report = analyze_candle_confirmation(_support_compression_snapshot(failure=True))
    setup = _hourly_setup(report)
    assert setup.status == ConfirmationStatus.FAILED
    assert setup.failed_at is not None
    assert setup.activated_at is None


def test_price_cross_without_required_context_does_not_claim_activation(monkeypatch) -> None:
    monkeypatch.setattr(
        confirmation_module,
        "detect_rsi_divergences",
        lambda _frame, _config: (),
    )

    report = analyze_candle_confirmation(
        _support_compression_snapshot(breakout="97")
    )
    setup = _hourly_setup(report)

    assert setup.status == ConfirmationStatus.CONTEXT_ALIGNED
    assert setup.activated_at is None
    assert "no_aligned_regular_bullish_rsi_divergence" in setup.missing_requirements


def test_mismatched_formation_report_is_rejected() -> None:
    first = _support_compression_snapshot()
    second = snapshot({timeframe: [value + 20 for value in BASE] for timeframe in TIMEFRAME_ORDER})
    with pytest.raises(ValueError):
        analyze_candle_confirmation(first, formations=analyze_candle_formations(second))


def test_api_is_deterministic_has_no_score_and_never_authorizes_trade() -> None:
    canonical = _support_compression_snapshot()
    first = analyze_candle_confirmation(canonical)
    assert first == analyze_candle_confirmation(canonical)

    response = TestClient(app).post(
        "/api/v1/research-v2/candle-confirmation",
        json=canonical.model_dump(mode="json"),
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["engine_version"] == "jovado-candle-confirmation-1.0.0"
    assert payload["trade_authorization"] is False
    serialized = str(payload).lower()
    assert "score" not in serialized and "confidence" not in serialized


def test_clean_room_confirmation_module_has_no_legacy_import() -> None:
    source = (
        Path(__file__).parents[2]
        / "app/domains/research_v2/candle_confirmation.py"
    ).read_text(encoding="utf-8")
    assert "app.engines" not in source
    assert "app.domains.chart_intelligence" not in source
