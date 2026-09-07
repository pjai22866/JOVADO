"""Batch job: run the 20 EMA Pullback (Chartink) scan across the whole
universe and upsert each hit into india.ema20_chartink_alerts.

Standalone entry point for manual runs / testing:

    backend/.venv/bin/python -m app.engines.data.jobs.detect_ema20_chartink
"""
from __future__ import annotations

import logging

from app.engines.research.ema20_chartink import run_ema20_chartink_scan

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_ema20_chartink_scan())
