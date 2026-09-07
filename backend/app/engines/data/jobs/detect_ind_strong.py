"""Batch job: run the IND Strong scan across the whole universe and
upsert each hit into india.ind_strong_alerts.

Standalone entry point for manual runs / testing:

    backend/.venv/bin/python -m app.engines.data.jobs.detect_ind_strong
"""
from __future__ import annotations

import logging

from app.engines.research.ind_strong import run_ind_strong_scan

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_ind_strong_scan())
