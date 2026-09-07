"""Batch job: run the Cup Pattern (52w High) scan across the whole
universe and upsert each hit into india.cup_pattern_alerts.

Standalone entry point for manual runs / testing:

    backend/.venv/bin/python -m app.engines.data.jobs.detect_cup_pattern
"""
from __future__ import annotations

import logging

from app.engines.research.cup_pattern import run_cup_pattern_scan

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_cup_pattern_scan())
