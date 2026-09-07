"""Batch job: run the VCP (Daily) scan across the whole universe and
upsert each hit into india.vcp_daily_alerts.

Standalone entry point for manual runs / testing:

    backend/.venv/bin/python -m app.engines.data.jobs.detect_vcp_daily
"""
from __future__ import annotations

import logging

from app.engines.research.vcp_daily import run_vcp_daily_scan

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_vcp_daily_scan())
