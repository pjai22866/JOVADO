from datetime import UTC, datetime

import httpx

from app.engines.research.company_disclosures import parse_shareholdings
from app.integrations.market_data.upstox import HttpUpstoxCandleClient


def test_promoter_filings_match_symbol_and_latest_revision_not_provider_order():
    row = {"symbol": "DEEDEV", "date": "30-SEP-2026", "pr_and_prgrp": "65.13", "broadcastDate": "16-OCT-2026 10:34:20"}
    old = {**row, "pr_and_prgrp": "64", "broadcastDate": "15-OCT-2026 10:34:20"}
    assert parse_shareholdings([row, old, {**row, "symbol": "OTHER"}], "DEEDEV")[0]["promoter_pct"] == 65.13
    assert parse_shareholdings([old, row], "DEEDEV")[0]["date"] == "2026-09-30"


def test_invalid_or_undated_ownership_never_becomes_zero():
    base = {"symbol": "DEEDEV", "date": "30-SEP-2026", "broadcastDate": "16-OCT-2026 10:34:20"}
    assert parse_shareholdings([{**base, "pr_and_prgrp": value} for value in ["NaN", "Infinity", "-1", "101", None]], "DEEDEV") == []
    assert parse_shareholdings([{**base, "date": "bad", "pr_and_prgrp": "65"}], "DEEDEV") == []
    assert parse_shareholdings({"error": "blocked"}, "DEEDEV") == []


def test_full_quote_resolves_trading_symbol_key_and_preserves_reference_and_session():
    class Token:
        def get_access_token(self):
            return "test-token"

    def handle(request):
        assert request.url.path == "/v3/market-quote/quotes"
        return httpx.Response(200, json={"data": {"NSE_EQ:DEEDEV": {
            "instrument_token": "NSE_EQ|TEST", "last_price": 110,
            "prev_close_price": 100, "reference_price": 105,
            "lower_circuit_limit": 94.5, "upper_circuit_limit": 115.5,
            "last_trade_time": "1793160000000", "ohlc": {"open": 108, "high": 112, "low": 106, "ts": 1793159100000},
        }}})

    client = HttpUpstoxCandleClient(Token(), client=httpx.Client(transport=httpx.MockTransport(handle)), clock=lambda: datetime(2026, 10, 28, tzinfo=UTC))
    q = client.fetch_ltp(instrument_key="NSE_EQ|TEST", full=True)
    assert q.previous_close == 100
    assert q.reference_price == 105  # circuit basis must not be previous close
    assert q.lower_circuit == 94.5 and q.high == 112
    assert q.session_timestamp == 1793159100000
