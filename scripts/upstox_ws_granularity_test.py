#!/usr/bin/env python3
"""Diagnostic tool, not part of the app: empirically measure Upstox's V3
WebSocket live market feed message granularity for one instrument.

Background: an Upstox staff member ("Ketan") stated on their own developer
forum that the live feed delivers "around 2-3 ticks per second per
instrument key in Full Mode" -- i.e. NOT tick-by-tick, coalesced updates.
A different staff member ("Ushnota") separately claimed "we are giving TBT
data via the APIs as well." This script settles it empirically instead of
trusting either claim: connect, subscribe to one liquid symbol in "full"
mode, log every incoming message with a local receive timestamp, and after
the session (or a short window) report actual message frequency and
whether LTT (exchange-reported last-trade-time) changes track real trade
activity or repeat/quantize in a way that reveals coalescing.

Standalone, self-contained (same style as sync_sqlite_daily.py) -- reads
the DB directly via psycopg rather than importing the backend `app`
package, so it can run without sys.path tricks.

Usage:
    backend/.venv/bin/python scripts/upstox_ws_granularity_test.py --test-seconds 30
        # quick connectivity smoke test (works outside market hours too --
        # verifies auth/connect/subscribe, even if no ticks arrive)

    backend/.venv/bin/python scripts/upstox_ws_granularity_test.py --capture
        # the real capture: runs until NSE market close (15:30 IST) or
        # Ctrl-C, logging every message to a JSONL file for analysis
"""
from __future__ import annotations

import argparse
import json
import signal
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import psycopg
import upstox_client

DEFAULT_DATABASE_URL = "postgresql://jovado:jovado_dev@localhost:5440/jovado"
DEFAULT_INSTRUMENT_KEY = "NSE_EQ|INE002A01018"  # RELIANCE
DEFAULT_SYMBOL_LABEL = "RELIANCE"
IST = ZoneInfo("Asia/Kolkata")
MARKET_CLOSE_TIME = (15, 30)

LOG_DIR = Path(__file__).resolve().parent.parent / "data" / "ws_granularity_logs"


def _get_access_token(database_url: str) -> str:
    with psycopg.connect(database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT access_token, expires_at FROM india.upstox_tokens "
                "ORDER BY obtained_at DESC LIMIT 1"
            )
            row = cur.fetchone()
    if row is None:
        raise RuntimeError("No Upstox token found in india.upstox_tokens -- log in via the header badge first")
    access_token, expires_at = row
    if datetime.now(tz=timezone.utc) >= expires_at:
        raise RuntimeError(f"Upstox token expired at {expires_at} -- log in again via the header badge")
    return access_token


def _seconds_until_market_close() -> float:
    now = datetime.now(tz=IST)
    close = now.replace(hour=MARKET_CLOSE_TIME[0], minute=MARKET_CLOSE_TIME[1], second=0, microsecond=0)
    if now >= close:
        return 0.0
    return (close - now).total_seconds()


def run(instrument_key: str, duration_seconds: float, log_path: Path, database_url: str) -> dict:
    access_token = _get_access_token(database_url)

    configuration = upstox_client.Configuration()
    configuration.access_token = access_token

    streamer = upstox_client.MarketDataStreamerV3(
        upstox_client.ApiClient(configuration), [instrument_key], "full"
    )

    stats = {"opened": False, "message_count": 0, "error_count": 0, "closed": False, "close_reason": None}
    start_monotonic: float | None = None
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_file = open(log_path, "w")

    def on_open():
        stats["opened"] = True
        nonlocal start_monotonic
        start_monotonic = time.monotonic()
        print(f"[{datetime.now(IST).isoformat()}] WS OPEN, subscribed to {instrument_key} (full mode)")

    def on_message(message):
        stats["message_count"] += 1
        receive_wall = datetime.now(IST)
        receive_monotonic = time.monotonic()
        record = {
            "recv_wall": receive_wall.isoformat(),
            "recv_monotonic": receive_monotonic,
            "message": message,
        }
        log_file.write(json.dumps(record, default=str) + "\n")
        log_file.flush()
        if stats["message_count"] <= 5 or stats["message_count"] % 200 == 0:
            print(f"  msg #{stats['message_count']} @ {receive_wall.isoformat()}: {message}")

    def on_error(error):
        stats["error_count"] += 1
        print(f"[{datetime.now(IST).isoformat()}] WS ERROR: {error}")

    def on_close(close_status_code=None, close_msg=None):
        stats["closed"] = True
        print(f"[{datetime.now(IST).isoformat()}] WS CLOSED (code={close_status_code}, msg={close_msg})")

    streamer.on("open", on_open)
    streamer.on("message", on_message)
    streamer.on("error", on_error)
    streamer.on("close", on_close)

    # streamer.connect() is NON-blocking -- it spawns a background thread
    # running the websocket-client event loop and returns immediately. The
    # SDK gives no "wait until closed" call, so the main thread has to sleep
    # for the requested duration itself, then explicitly disconnect.
    stop_event = threading.Event()

    def _handle_sigint(signum, frame):
        print("\nInterrupted -- disconnecting...")
        stats["close_reason"] = "sigint"
        stop_event.set()

    signal.signal(signal.SIGINT, _handle_sigint)

    print(f"Connecting to Upstox WS feed for {duration_seconds:.0f}s (log: {log_path})...")
    streamer.connect()
    stop_event.wait(timeout=duration_seconds)
    if not stop_event.is_set():
        stats["close_reason"] = "duration_elapsed"
    streamer.disconnect()
    time.sleep(1.0)  # let the on_close callback fire before we close the log file

    log_file.close()
    return stats


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--instrument-key", default=DEFAULT_INSTRUMENT_KEY)
    parser.add_argument("--database-url", default=DEFAULT_DATABASE_URL)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--test-seconds", type=float, help="Short connectivity smoke test, runs this many seconds then exits")
    mode.add_argument("--capture", action="store_true", help="Real capture: runs until NSE market close (15:30 IST)")
    args = parser.parse_args()

    if args.capture:
        duration = _seconds_until_market_close()
        if duration <= 0:
            print("Market is already closed for today (past 15:30 IST) -- nothing to capture. Run again during market hours.")
            sys.exit(1)
        label = "capture"
    else:
        duration = args.test_seconds
        label = "test"

    timestamp = datetime.now(IST).strftime("%Y%m%d_%H%M%S")
    log_path = LOG_DIR / f"upstox_ws_{label}_{timestamp}.jsonl"

    stats = run(args.instrument_key, duration, log_path, args.database_url)

    print("\n=== Summary ===")
    print(f"Connected: {stats['opened']}")
    print(f"Messages received: {stats['message_count']}")
    print(f"Errors: {stats['error_count']}")
    print(f"Log file: {log_path}")


if __name__ == "__main__":
    main()
