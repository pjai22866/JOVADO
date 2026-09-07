"""Batch job: run the CSS scan across the whole universe and upsert
each hit into india.css_alerts.

Standalone entry point for manual runs / testing:

    backend/.venv/bin/python -m app.engines.data.jobs.detect_css
"""
from __future__ import annotations

import logging

from app.engines.research.css import run_css_scan

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_css_scan())
