"""A tiny local OAuth return listener for the registered Upstox callback URL.

JOVADO's application API runs on port 8021.  The already registered Upstox
redirect address uses port 8020, so this deliberately small process receives
only the OAuth return and stores the token in the same local PostgreSQL
database.  It avoids running a second copy of JOVADO's setup-monitor worker.
"""
import os

from fastapi import FastAPI, Response
from sqlalchemy import text

from app.api.data import upstox_auth
from app.db.base import engine


app = FastAPI(title="TradON Upstox OAuth callback")
app.include_router(upstox_auth.router)


@app.get("/health")
def health(response: Response) -> dict[str, object]:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        response.status_code = 503
        return {"status": "degraded", "db_ok": False}
    return {"status": "ok", "db_ok": True, "service": "upstox-callback",
            "runtime_stamp": os.getenv("JOVADO_RUNTIME_STAMP")}
