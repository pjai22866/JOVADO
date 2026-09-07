"""Batch job: OBV+RSI-derived heat classification for every symbol
across all 53 indices' constituent lists, upserted into
india.symbol_heat. Feeds the Indices tile grid's breadth bar +
heat-dot strip.

Same scheduling status as the other daily batches in this file's
sibling jobs -- meant to run as a step of daily_pipeline.py, runnable
standalone for now:

    backend/.venv/bin/python -m app.engines.data.jobs.compute_symbol_heat
"""
from __future__ import annotations

import logging

from app.engines.research.all_index import run_symbol_heat_computation

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_symbol_heat_computation())
