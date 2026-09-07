"""Batch job: run the VCP (Weekly) scan across the whole universe and
upsert each hit into india.vcp_weekly_alerts.

Standalone entry point for manual runs / testing:

    backend/.venv/bin/python -m app.engines.data.jobs.detect_vcp_weekly
"""
from __future__ import annotations

import logging

from app.engines.research.vcp_weekly import run_vcp_weekly_scan

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_vcp_weekly_scan())
