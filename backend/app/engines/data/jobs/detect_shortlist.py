"""Batch job: run the Shortlist scan across the whole universe and
upsert each hit into india.shortlist_alerts.

Standalone entry point for manual runs / testing:

    backend/.venv/bin/python -m app.engines.data.jobs.detect_shortlist
"""
from __future__ import annotations

import logging

from app.engines.research.shortlist import run_shortlist_scan

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_shortlist_scan())
