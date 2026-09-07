"""Batch job: run the 20 EMA scan across the whole universe and upsert
each hit into india.ema20_alerts.

Same scheduling status as detect_daily_breakout.py -- meant to run
in-process as a step of the daily pipeline (see daily_pipeline.py).
Standalone entry point for manual runs / testing:

    backend/.venv/bin/python -m app.engines.data.jobs.detect_twenty_ema
"""
from __future__ import annotations

import logging

from app.engines.research.twenty_ema import run_ema20_scan

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_ema20_scan())
