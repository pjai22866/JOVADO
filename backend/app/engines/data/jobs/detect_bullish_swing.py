"""Batch job: run the Bullish Swing Trading scan across the whole
universe and upsert each hit into india.bullish_swing_alerts.

Standalone entry point for manual runs / testing:

    backend/.venv/bin/python -m app.engines.data.jobs.detect_bullish_swing
"""
from __future__ import annotations

import logging

from app.engines.research.bullish_swing import run_bullish_swing_scan

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_bullish_swing_scan())
