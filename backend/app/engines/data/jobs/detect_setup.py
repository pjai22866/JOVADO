"""Batch job: run the Setup scan across the whole universe and upsert
each hit into india.setup_alerts.

Standalone entry point for manual runs / testing:

    backend/.venv/bin/python -m app.engines.data.jobs.detect_setup
"""
from __future__ import annotations

import logging

from app.engines.research.setup import run_setup_scan

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_setup_scan())
