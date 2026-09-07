"""Batch job: run the Prev 3-Week Tight Base scan across the whole
universe and upsert each hit into india.tight_base_3w_alerts.

Standalone entry point for manual runs / testing:

    backend/.venv/bin/python -m app.engines.data.jobs.detect_tight_base_3w
"""
from __future__ import annotations

import logging

from app.engines.research.tight_base_3w import run_tight_base_3w_scan

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_tight_base_3w_scan())
