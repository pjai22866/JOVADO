"""Batch job: run the Inside Bar scan across the whole universe and
upsert each hit into india.inside_bar_alerts.

Same scheduling status as detect_pattern_alerts.py / detect_staircase_alerts.py
-- meant to run in-process as a step of the daily pipeline (see
daily_pipeline.py). Standalone entry point for manual runs / testing:

    backend/.venv/bin/python -m app.engines.data.jobs.detect_inside_bar
"""
from __future__ import annotations

import logging

from app.engines.research.inside_bar import run_inside_bar_scan

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_inside_bar_scan())
