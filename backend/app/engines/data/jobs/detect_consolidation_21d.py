"""Batch job: run the 21D Consolidation BO scan across the whole
universe and upsert each hit into india.consolidation_21d_alerts.

Standalone entry point for manual runs / testing:

    backend/.venv/bin/python -m app.engines.data.jobs.detect_consolidation_21d
"""
from __future__ import annotations

import logging

from app.engines.research.consolidation_21d import run_consolidation_21d_scan

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_consolidation_21d_scan())
