"""Batch job: run the Daily Breakout scan across the whole universe and
upsert each hit into india.daily_breakout_alerts.

Same scheduling status as detect_inside_bar.py -- meant to run in-process
as a step of the daily pipeline (see daily_pipeline.py). Standalone entry
point for manual runs / testing:

    backend/.venv/bin/python -m app.engines.data.jobs.detect_daily_breakout
"""
from __future__ import annotations

import logging

from app.engines.research.daily_breakout import run_daily_breakout_scan

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_daily_breakout_scan())
