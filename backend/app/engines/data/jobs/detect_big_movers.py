"""Batch job: run the Big Movers scan across the whole universe and
upsert each hit into india.big_movers_alerts.

Standalone entry point for manual runs / testing:

    backend/.venv/bin/python -m app.engines.data.jobs.detect_big_movers
"""
from __future__ import annotations

import logging

from app.engines.research.big_movers import run_big_movers_scan

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_big_movers_scan())
