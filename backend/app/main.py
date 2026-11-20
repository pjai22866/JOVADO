from fastapi import FastAPI, Request, Response
from contextlib import asynccontextmanager
from threading import Event, Thread
from secrets import compare_digest
import os
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse
from sqlalchemy import text

from app.api import chart_intelligence, notifications, research_v2, research_v2_live, scan_workspace, home, technical_screener
from app.api.data import upstox_auth
from app.api.footprint import footprint
from app.api.research import all_index, big_movers, bullish_swing, chart_drawings, consolidation_21d, css, cup_pattern, daily_breakout, gcd, ind_strong, inside_bar, ipo, pattern_alerts, ppc, rvb_breakout, scan_hub_matches, sector_heatmap, seasonality, setup, shoot_demand, shortlist, sr_swave, staircase_alerts, stock_profile, symbols, tight_base_3w, tight_close_3w, twenty_ema, vcp_daily, vcp_weekly
from app.db.base import engine

@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.services.setup_monitor_worker import run_monitor
    stop = Event()
    if os.getenv('JOVADO_FNO_RESTRICTIONS_REFRESH', '1') == '1':
        from app.services.fno_restrictions import run_restriction_checks
        Thread(target=run_restriction_checks, args=(stop,), daemon=True, name='fno-restriction-checks').start()
    worker = None
    # The monitor can recalculate every watched symbol once per minute.  That
    # is useful on a dedicated always-on server, but on a laptop it spends
    # battery and can repeatedly call market providers while the user is only
    # reading another JOVADO tab.  The relevant research screen still refreshes
    # a symbol immediately when the user asks for it; continuous monitoring is
    # now an explicit opt-in for a future always-on deployment.
    if os.getenv("JOVADO_SETUP_MONITOR_ENABLED", "0") == "1":
        worker = Thread(target=run_monitor, args=(stop,), daemon=True, name="setup-monitor")
        worker.start()
    live_worker=None
    if os.getenv("JOVADO_LIVE_COLLECTOR_ENABLED", "0") == "1":
        from app.services.bulk_hourly_close_sync import run_bulk_hourly_close_sync
        from app.services.live_market_collector import start_collector
        from app.services.opening_range_sync import run_opening_range_sync
        from app.services.sma_hourly_sync import run_hourly_sync
        live_worker=start_collector(stop)
        Thread(target=run_hourly_sync, args=(stop,), daemon=True, name="sma-hourly-sync").start()
        Thread(target=run_bulk_hourly_close_sync, args=(stop,), daemon=True, name="bulk-hourly-close-sync").start()
        Thread(target=run_opening_range_sync, args=(stop,), daemon=True, name="opening-range-sync").start()
    try:
        yield
    finally:
        stop.set()
        if live_worker:
            # Persist already-closed bars even if a historical HTTP request is
            # still unwinding on the daemon worker during shutdown.
            from app.services.live_market_collector import flush_bars
            try:flush_bars()
            except Exception:pass
            live_worker.join(timeout=3)


app = FastAPI(title="TradON API", lifespan=lifespan)
bridge_token = os.environ.get("TRADON_API_BRIDGE_TOKEN")
if bridge_token:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "backend", "[::1]"])

# Dev-only: the frontend (localhost:3010) and backend (localhost:8020) are
# different origins, so every client-side fetch (chart, ticker, symbol
# search) needs this — server-side fetches in Next.js server components
# aren't subject to CORS at all, which is why the initial page load worked
# without it and only the client-side pieces were broken.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3010",
        "http://127.0.0.1:3010",
        "http://localhost:3011",
        "http://127.0.0.1:3011",
    ],
    # PATCH/DELETE added for chart_drawings -- the first write-capable API
    # in this app beyond POST (Upstox OAuth callback).
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["*"],
)

@app.middleware("http")
async def reject_cross_site_writes(request: Request, call_next):
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        if request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "Cross-site writes are disabled."}, status_code=403)
        supplied = request.headers.get("x-tradon-api-bridge", "")
        if bridge_token and not compare_digest(supplied.encode(), bridge_token.encode()):
            return JSONResponse({"detail": "Open this action from the TradON dashboard."}, status_code=403)
    return await call_next(request)


app.include_router(stock_profile.router)
app.include_router(all_index.router)
app.include_router(sector_heatmap.router)
app.include_router(seasonality.router)
app.include_router(gcd.router)
app.include_router(symbols.router)
app.include_router(pattern_alerts.router)
app.include_router(staircase_alerts.router)
app.include_router(inside_bar.router)
app.include_router(daily_breakout.router)
app.include_router(twenty_ema.router)
app.include_router(ipo.router)
app.include_router(shoot_demand.router)
app.include_router(cup_pattern.router)
app.include_router(big_movers.router)
app.include_router(consolidation_21d.router)
app.include_router(vcp_weekly.router)
app.include_router(vcp_daily.router)
app.include_router(tight_close_3w.router)
app.include_router(ppc.router)
app.include_router(bullish_swing.router)
app.include_router(rvb_breakout.router)
app.include_router(tight_base_3w.router)
app.include_router(setup.router)
app.include_router(shortlist.router)
app.include_router(css.router)
app.include_router(ind_strong.router)
app.include_router(sr_swave.router)
app.include_router(scan_hub_matches.router)
app.include_router(upstox_auth.router)
app.include_router(footprint.router)
app.include_router(chart_drawings.router)
app.include_router(chart_intelligence.router)
app.include_router(research_v2.router)
app.include_router(research_v2_live.router)
app.include_router(scan_workspace.router)
app.include_router(technical_screener.router)
app.include_router(notifications.router)
app.include_router(home.router)


@app.get("/health")
def health(response: Response):
    db_ok = True
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
        response.status_code = 503

    return {
        "status": "ok" if db_ok else "degraded",
        "db_ok": db_ok,
        # The launcher compares this non-secret source fingerprint before it
        # treats an existing listener as current.  A healthy old process is
        # not a successful update.
        "runtime_stamp": os.getenv("JOVADO_RUNTIME_STAMP"),
    }
