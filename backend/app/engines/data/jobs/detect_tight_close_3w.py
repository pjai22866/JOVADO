"""Batch job: run the 3-Week Tight Close scan across the whole universe
and upsert each hit into india.tight_close_3w_alerts.

Standalone entry point for manual runs / testing:

    backend/.venv/bin/python -m app.engines.data.jobs.detect_tight_close_3w
"""
from __future__ import annotations

import logging

from app.engines.research.tight_close_3w import run_tight_close_3w_scan

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_tight_close_3w_scan())
