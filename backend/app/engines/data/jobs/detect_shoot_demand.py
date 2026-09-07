"""Batch job: run the Shoot From Demand Zone scan across the whole
universe and upsert each hit into india.shoot_demand_alerts.

Standalone entry point for manual runs / testing:

    backend/.venv/bin/python -m app.engines.data.jobs.detect_shoot_demand
"""
from __future__ import annotations

import logging

from app.engines.research.shoot_demand import run_shoot_demand_scan

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_shoot_demand_scan())
