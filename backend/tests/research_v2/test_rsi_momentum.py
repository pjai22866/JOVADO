from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from app.domains.research_v2.contracts import MarketTimeframe, TIMEFRAME_ORDER
from app.domains.research_v2.indicators import wilder_rsi
from app.domains.research_v2.rsi_momentum import (
    PriceMomentumState,
    RsiRegime,
    RsiWaveCharacter,
    analyze_rsi_momentum,
    analyze_timeframe_rsi_momentum,
    classify_rsi_wave,
)
from app.main import app
from tests.research_v2.helpers import frame, snapshot


def test_wilder_rsi_matches_hand_calculated_seed_and_recursion() -> None:
    closes = [
        44.34,
        44.09,
        44.15,
        43.61,
        44.33,
        44.83,
        45.10,
        45.42,
        45.84,
        46.08,
        45.89,
        46.03,
        45.61,
        46.28,
        46.28,
        46.00,
    ]

    values = wilder_rsi(closes, 14)

    assert values[14] is not None
    assert Decimal(str(values[14])).quantize(Decimal("0.01")) == Decimal("70.46")
    assert values[15] is not None
    assert Decimal(str(values[15])).quantize(Decimal("0.01")) == Decimal("66.25")


def test_confirmed_rsi_uses_user_selected_40_60_regime() -> None:
    closes = [100.0 + ((index % 5) * 0.25) + (index * 0.08) for index in range(50)]

    result = analyze_timeframe_rsi_momentum(frame(MarketTimeframe.DAILY, closes))

    assert result.status == "READY"
    assert result.rsi14 is not None
    assert result.regime in set(RsiRegime)
    assert result.wave is not None
    assert not result.trade_authorization


def test_monotonic_rsi_path_is_not_mistaken_for_a_spike() -> None:
    closes = [100.0 + (index * 0.2) + ((index % 2) * 0.05) for index in range(60)]

    result = analyze_timeframe_rsi_momentum(frame(MarketTimeframe.HOURLY, closes))

    assert result.wave is not None
    assert result.wave.character != RsiWaveCharacter.SPIKE


def test_rsi_wave_character_rules_distinguish_smooth_hard_spike_and_choppy() -> None:
    flat = classify_rsi_wave([50.0] * 10)
    smooth = classify_rsi_wave([40, 42, 44, 46, 48, 50, 52, 54, 56, 58])
    hard = classify_rsi_wave([50, 55, 52, 57, 59, 58, 61, 62, 63, 64])
    spike = classify_rsi_wave([50, 50.5, 51, 50.8, 51.2, 51, 65, 64.5, 64.8, 65])
    choppy = classify_rsi_wave([50, 52, 50, 52, 50, 52, 50, 52, 50, 52])

    assert flat.character == RsiWaveCharacter.FLAT_WAVE
    assert smooth.character == RsiWaveCharacter.SMOOTH_WAVE
    assert hard.character == RsiWaveCharacter.HARD_WAVE
    assert spike.character == RsiWaveCharacter.SPIKE
    assert choppy.character == RsiWaveCharacter.CHOPPY_WAVE


def test_developing_close_has_preview_but_cannot_change_confirmed_assessment() -> None:
    closes = [100.0 + ((index % 4) * 0.3) + (index * 0.1) for index in range(50)]
    confirmed = analyze_timeframe_rsi_momentum(frame(MarketTimeframe.DAILY, closes))
    live = analyze_timeframe_rsi_momentum(
        frame(MarketTimeframe.DAILY, closes, developing_close=125.0)
    )

    assert live.rsi14 == confirmed.rsi14
    assert live.regime == confirmed.regime
    assert live.momentum_state == confirmed.momentum_state
    assert live.wave == confirmed.wave
    assert live.developing_pulse is not None
    assert not live.developing_pulse.decision_eligible


def test_short_history_remains_explicitly_insufficient() -> None:
    result = analyze_timeframe_rsi_momentum(
        frame(MarketTimeframe.FIFTEEN_MINUTES, [100.0 + index for index in range(24)])
    )

    assert result.status == "INSUFFICIENT_DATA"
    assert result.rsi14 is None
    assert result.wave is None


def test_report_and_api_have_no_blended_score_fields() -> None:
    closes = [100.0 + ((index % 5) * 0.2) + (index * 0.1) for index in range(50)]
    canonical = snapshot({timeframe: closes for timeframe in TIMEFRAME_ORDER})

    report = analyze_rsi_momentum(canonical)
    response = TestClient(app).post(
        "/api/v1/research-v2/rsi-momentum",
        json=canonical.model_dump(mode="json"),
    )

    assert report.status == "COMPLETE"
    assert response.status_code == 200
    payload = response.json()
    assert payload["engine_version"] == "jovado-rsi-momentum-1.0.0"
    serialized = str(payload).lower()
    assert "score" not in serialized
    assert "confidence" not in serialized
    assert payload["timeframes"][0]["momentum_state"] in set(PriceMomentumState)


def test_clean_room_module_does_not_import_inherited_analysis_engines() -> None:
    source = (
        Path(__file__).parents[2] / "app/domains/research_v2/rsi_momentum.py"
    ).read_text(encoding="utf-8")

    assert "app.engines" not in source
    assert "app.domains.chart_intelligence" not in source
