"""Batch job: detect accumulation signals (delivery staircases and
unanimous bullish votes) across the whole universe and upsert each into
india.staircase_alerts.

Same scheduling status as recompute_verdicts.py / detect_pattern_alerts.py
— meant to run in-process as a step of the daily NSE data fetch job,
which isn't ported yet, so for now this runs standalone:

    backend/.venv/bin/python -m app.engines.data.jobs.detect_staircase_alerts
"""
from __future__ import annotations

import logging

from app.engines.research.staircase_alerts import run_staircase_alert_detection

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_staircase_alert_detection())
