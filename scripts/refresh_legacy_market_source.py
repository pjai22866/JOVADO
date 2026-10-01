#!/usr/bin/env python3
"""Refresh JOVADO's proven local NSE source before the PostgreSQL sync.

The Streamlit dashboard already owns a mature local SQLite cache.  JOVADO
uses that same cache as its raw-data boundary, but this worker makes the
after-market update part of *JOVADO's* one scheduled workflow rather than
depending on a separately remembered legacy task.

It intentionally fetches only a small recent recovery window. Existing
completed sessions are skipped by the legacy fetchers, so this is idempotent:
safe to retry after an NSE timeout and safe to run when a prior update worked.
No trading decision is made here.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


# This is the live source owner of data/nse.db.  The separate
# trading-dashboard-main-2 folder is a UI/code snapshot and must never be
# allowed to create a second empty `data/nse.db` by accident.
DEFAULT_LEGACY_ROOT = Path("/Users/jaimin/Downloads/JAIMIN PYTHON/scanner and delivery data")
INDIA_TIME = ZoneInfo("Asia/Kolkata")


def main() -> int:
    root = Path(os.environ.get("JOVADO_LEGACY_SOURCE_ROOT", str(DEFAULT_LEGACY_ROOT))).expanduser()
    if not (root / "fetch_data.py").is_file() or not (root / "fo_data.py").is_file():
        print(json.dumps({"ok": False, "reason": f"Legacy source is unavailable at {root}"}))
        return 1

    # These modules deliberately retain their original relative `data/nse.db`
    # path. Import them only after changing to their own project directory.
    os.chdir(root)
    sys.path.insert(0, str(root))
    try:
        import fetch_data
        import fo_data

        # Seven calendar days is enough to repair a holiday/weekend/retry gap
        # while each fetcher skips dates already committed to nse.db.
        fetch_data.run(days_back=7)
        fo_result = fo_data.download_fo_data(days_back=7)
        fii_dii_result = fo_data.fetch_fii_dii()
    except Exception as exc:  # The caller retains old confirmed data on failure.
        print(json.dumps({"ok": False, "reason": str(exc)[:500]}))
        return 1

    print(json.dumps({
        "ok": True,
        "completed_at": datetime.now(INDIA_TIME).isoformat(),
        "recovery_window_days": 7,
        "fo": fo_result,
        "fii_dii": fii_dii_result,
    }, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
