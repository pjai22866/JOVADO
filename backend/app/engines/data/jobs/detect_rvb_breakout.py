"""Batch job: run the RVB Breakout scan across the whole universe and
upsert each hit into india.rvb_breakout_alerts.

Standalone entry point for manual runs / testing:

    backend/.venv/bin/python -m app.engines.data.jobs.detect_rvb_breakout
"""
from __future__ import annotations

import logging

from app.engines.research.rvb_breakout import run_rvb_breakout_scan

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_rvb_breakout_scan())
