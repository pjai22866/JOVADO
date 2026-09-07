"""Batch job: detect newly-qualifying delivery patterns across the whole
universe and upsert each into india.pattern_alerts.

Same scheduling status as recompute_verdicts.py: meant to run in-process
as a step of the daily NSE data fetch job (after recompute_verdicts, so
it benefits from a fresh verdict_cache too, though it doesn't currently
read from it). The daily fetch job isn't ported yet, so for now this
runs standalone:

    backend/.venv/bin/python -m app.engines.data.jobs.detect_pattern_alerts

Deliberately backend-only this round — no Telegram wiring. The bot can
later just import run_pattern_alert_detection() or query
india.pattern_alerts directly; nothing about this job's shape needs to
change for that.
"""
from __future__ import annotations

import logging

from app.engines.research.pattern_alerts import run_pattern_alert_detection

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_pattern_alert_detection())
