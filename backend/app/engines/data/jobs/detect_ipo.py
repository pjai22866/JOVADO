"""Batch job: run the IPO / New Listings scan across the whole universe
and upsert each hit into india.ipo_alerts.

Standalone entry point for manual runs / testing:

    backend/.venv/bin/python -m app.engines.data.jobs.detect_ipo
"""
from __future__ import annotations

import logging

from app.engines.research.ipo import run_ipo_scan

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_ipo_scan())
