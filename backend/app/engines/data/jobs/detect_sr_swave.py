"""Batch job: run the SR Trading (S Wave) scan across the whole
universe and upsert each hit into india.sr_swave_alerts.

Standalone entry point for manual runs / testing:

    backend/.venv/bin/python -m app.engines.data.jobs.detect_sr_swave
"""
from __future__ import annotations

import logging

from app.engines.research.sr_swave import run_sr_swave_scan

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_sr_swave_scan())
