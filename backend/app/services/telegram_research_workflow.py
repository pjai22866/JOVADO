"""Dated Telegram presentations over JOVADO's canonical research engines."""
from __future__ import annotations

import calendar
import json
from datetime import date, datetime, timedelta

from sqlalchemy import text

from app.engines.research.gcd_cycle import _history, _technical_context
from app.engines.research.delivery_snapshot import build_delivery_snapshot
from app.engines.research.market_maps import get_market_map
from app.engines.research.seasonality import get_monthly_seasonality_universe
from app.services.market_data_freshness import INDIA_TIME, market_source_freshness


def dated(value) -> str:
    try:
        return date.fromisoformat(str(value)[:10]).strftime("%d-%m-%y")
    except (ValueError, TypeError):
        return "Unavailable"


def cycle_start(cycle: dict, as_of: date) -> date | None:
    raw = cycle.get('anchor_date') or cycle.get('start_date')
    try:
        anchor = date.fromisoformat(str(raw)[:10])
    except ValueError:
        return None
    # Annual anchors can retain the current year while their next occurrence
    # is next year. Resolve only that explicit UPCOMING rollover.
    days = cycle.get('days_to_window')
    if anchor < as_of and cycle.get('state') == 'UPCOMING' and isinstance(days, int) and days >= 0:
        return as_of + timedelta(days=days)
    return anchor


def split_messages(title: str, sections: list[str], as_of) -> list[str]:
    """Keep each card together and every Telegram part independently dated."""
    header = f"{title}\nData as of: {dated(as_of)}\n\n"
    parts, body = [], ""
    for section in sections:
        if len(header + body + section) > 3500 and body:
            parts.append(header + body.rstrip())
            body = ""
        body += section + "\n\n"
    if body or not parts:
        parts.append(header + (body.rstrip() or "No verified matches."))
    return [f"{message}\nPart {i}/{len(parts)}" for i, message in enumerate(parts, 1)]


def theme_sections(cards: list[tuple[str, str]]) -> list[str]:
    groups = {}
    for sector, card in cards:
        groups.setdefault(sector, []).append(card)
    result = []
    for sector, members in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0])):
        if len(members) > 1:
            result.append(f'📌 SECTOR CLUSTER · {sector} · {len(members)} entries')
        result.extend(members)
    return result


def stock_snapshot(symbol: str, history=None) -> dict:
    history = _history(symbol) if history is None else history
    if history.empty:
        return {"symbol": symbol, "as_of": None, "technical": {}, "delivery": {}}
    from app.engines.research.trend_analyzer import _check_market_structure
    from app.engines.research.stock_profile import resample_ohlcv
    structure = {"daily": _check_market_structure(history, '1d')['status'], "weekly": _check_market_structure(resample_ohlcv(history, 'W-FRI'), '1w')['status']}
    return {
        "symbol": symbol,
        "as_of": history.iloc[-1]["DATE"].date().isoformat(),
        "technical": _technical_context(history, "bullish"),
        "delivery": build_delivery_snapshot(history),
        "structure": structure,
    }


def flow_card(snapshot: dict) -> str:
    technical, delivery = snapshot["technical"], snapshot["delivery"]
    volume, obv = delivery.get("volume") or {}, delivery.get("obv") or {}
    turnover = (delivery.get('liquidity') or {}).get('avg_turnover_20d')
    fno = get_market_map('fno', 20)
    positioning = next((r for r in fno.get('rows', []) if r.get('symbol') == snapshot['symbol']), None)
    fno_line = f"F&O: {positioning.get('positioning')} · as of {dated(positioning.get('as_of'))}" if positioning else f"F&O: unavailable for this symbol · latest source {dated(fno.get('as_of'))}"
    return "\n".join([
        f"📦 {snapshot['symbol']} • Flow & structure",
        f"Price as of: {dated(snapshot.get('as_of'))}",
        f"Delivery as of: {dated(delivery.get('data_as_of'))}",
        f"Daily: {(technical.get('daily') or {}).get('trend') or 'Unavailable'} · Weekly: {(technical.get('weekly') or {}).get('trend') or 'Unavailable'}",
        f"Delivery: {delivery.get('baseline_trend', 'Unavailable')} · OBV: {obv.get('trend', 'Unavailable')}",
        f"Delivery 5D / 20D: {delivery.get('avg_5d_pct', '—')}% / {delivery.get('avg_20d_pct', '—')}%",
        f"Volume vs 20D: {volume.get('vs_own_20d', '—')}×",
        f"20D average turnover: {'₹' + format(float(turnover), ',.0f') if turnover is not None else 'Unavailable'}",
        f"OBV divergence: {obv.get('divergence', 'Unavailable')} · Delivery divergence: {(delivery.get('delivery_signal') or {}).get('divergence', 'Unavailable')}",
        f"Dry-up: {(volume.get('dry_up') or {}).get('consecutive_days', 0)} days · Delivery staircase: {((delivery.get('participation') or {}).get('delivery') or {}).get('staircase', {}).get('active', False)}",
        f"Structure: Daily {(snapshot.get('structure') or {}).get('daily', 'Unavailable')} / Weekly {(snapshot.get('structure') or {}).get('weekly', 'Unavailable')}",
        "Weekly context includes this week's completed daily candles.",
        f"Observation: {(delivery.get('participation') or {}).get('observation', 'Review current evidence')}",
        fno_line,
    ])


def daily_flow_sections(as_of: date, *, exclude_symbols: set[str] | None = None, max_names: int = 6) -> list[str]:
    maps = get_market_map("delivery", 20)
    rows = [r for r in maps.get("rows", []) if str(r.get("as_of")) == as_of.isoformat()]
    liquid = [r for r in rows if (r.get("turnover_average_20d") or 0) >= 10_000_000]
    ranked = sorted(liquid, key=lambda r: (-(r.get("delivery_shock") or 0), r["symbol"]))
    selected, seen = [], set(exclude_symbols or ())
    selected_count = 0
    for label, predicate in (
        ("🟢 PARTICIPATION WATCH", lambda r: (r.get("delivery_shock") or 0) >= 1.2 and (r.get("volume_shock") or 0) >= 1.2 and (r.get("return_pct") or 0) > 0),
        ("🟡 EARLY PREPARATION", lambda r: r.get("delivery_consistency") == "RISING"),
        ("🔴 WEAKNESS WATCH", lambda r: (r.get("delivery_shock") or 0) >= 1.2 and (r.get("return_pct") or 0) < 0),
    ):
        names = []
        for row in ranked:
            if selected_count >= max_names:
                break
            if row["symbol"] in seen or not predicate(row):
                continue
            seen.add(row["symbol"])
            selected_count += 1
            snapshot = stock_snapshot(row["symbol"])
            names.append(f"• {row['symbol']} · {row.get('primary_group')} · delivery {row.get('delivery_shock')}× · volume {row.get('volume_shock')}× · OBV {(snapshot['delivery'].get('obv') or {}).get('trend', 'Unavailable')}")
            if len(names) >= 2:
                break
        selected.append(label + "\n" + ("\n".join(names) or "No verified names."))
    fno = get_market_map("fno", 20)
    fno_rows = [r for r in fno.get("rows", []) if str(r.get("as_of")) == as_of.isoformat()]
    selected.append("F&O as of: " + dated(fno.get("as_of")) + "\n" + " · ".join(
        f"{state.replace('_', ' ').title()}: {sum(r.get('positioning') == state for r in fno_rows)}"
        for state in ("LONG_BUILDUP", "SHORT_BUILDUP", "SHORT_COVERING", "LONG_UNWINDING")
    ) if fno_rows else "F&O: current-session positioning unavailable; older rows excluded.")
    return selected


def index_overview(db, as_of: date) -> str:
    rows = db.execute(text("""
        WITH ranked AS (
          SELECT h.index_name, h.date, h.value,
                 row_number() OVER (PARTITION BY h.index_name ORDER BY h.date DESC) rn
          FROM india.index_value_history h WHERE h.date <= :day AND h.source='NIFTY_INDICES_OFFICIAL'
        ), endpoints AS (
          SELECT max(date) FILTER (WHERE rn=2) prior_date,
                 max(date) FILTER (WHERE rn=21) base_date
          FROM ranked WHERE index_name='Nifty 50'
        )
        SELECT index_name, max(date) as_of,
          max(value) FILTER (WHERE rn=1) latest,
          max(value) FILTER (WHERE date=endpoints.prior_date) prior,
          max(value) FILTER (WHERE date=endpoints.base_date) base
        FROM ranked CROSS JOIN endpoints WHERE rn<=21 GROUP BY index_name
    """), {"day": as_of}).mappings().all()
    valid = {r["index_name"]: r for r in rows if r["as_of"] == as_of}
    benchmark = valid.get("Nifty 50")
    if not benchmark:
        return "Nifty/index overview: verified benchmark close unavailable."
    lines = ["📊 ALL-INDEX OVERVIEW"]
    for key, label in (("prior", "Last session"), ("base", "20 sessions")):
        if not benchmark[key]:
            lines.append(f"{label}: benchmark history building")
            continue
        b_return = float(benchmark["latest"] / benchmark[key] - 1) * 100
        comparisons = sorted([
            (name, float(r["latest"] / r[key] - 1) * 100 - b_return)
            for name, r in valid.items() if name != "Nifty 50" and r[key]
        ], key=lambda row: row[1], reverse=True)
        strong = [(name, value) for name, value in comparisons if value > 0]
        weak = [(name, value) for name, value in reversed(comparisons) if value < 0]
        lines.extend([
            f"{label} · Nifty {b_return:+.2f}% · Ahead {len(strong)} / Behind {len(weak)}",
            "🟢 " + (" · ".join(f"{name} {value:+.1f}%" for name, value in strong[:3]) or "None"),
            "🔴 " + (" · ".join(f"{name} {value:+.1f}%" for name, value in weak[:3]) or "None"),
        ])
    lines.append(f"Coverage: {len(valid)}/{len(rows)} indices have this session's close.")
    return "\n".join(lines)


def market_stock_rows(db, report: dict, as_of: date) -> dict:
    """Stock comparison uses identical official benchmark endpoint dates.

    Keep the Telegram morning path local: the interactive Action Desk also
    hydrates live UI context, which is unnecessary for a completed-close plan.
    """
    dates = db.execute(text("SELECT date FROM india.index_value_history WHERE index_name=:name AND date<=:day AND source='NIFTY_INDICES_OFFICIAL' ORDER BY date DESC LIMIT 21"), {'name': 'Nifty 50', 'day': as_of}).scalars().all()
    if len(dates) < 21 or dates[0] != as_of:
        return {'rows': []}
    rows = db.execute(text('''
        SELECT ic.index_name, p.symbol, p.close, prior.close prior_close,
               idx.value index_close, idxprior.value index_prior,
               n.value nifty_close, nprior.value nifty_prior
        FROM india.index_constituents ic
        JOIN india.prices p ON p.symbol=ic.symbol AND p.date=:day
        JOIN india.prices prior ON prior.symbol=p.symbol AND prior.date=:prior
        JOIN india.index_value_history idx ON idx.index_name=ic.index_name AND idx.date=:day
        JOIN india.index_value_history idxprior ON idxprior.index_name=ic.index_name AND idxprior.date=:prior
        JOIN india.index_value_history n ON n.index_name='Nifty 50' AND n.date=:day
        JOIN india.index_value_history nprior ON nprior.index_name='Nifty 50' AND nprior.date=:prior
        WHERE ic.index_name=ANY(:indices)
          AND idx.source='NIFTY_INDICES_OFFICIAL' AND idxprior.source='NIFTY_INDICES_OFFICIAL'
          AND n.source='NIFTY_INDICES_OFFICIAL' AND nprior.source='NIFTY_INDICES_OFFICIAL'
    '''), {'day': as_of, 'prior': dates[-1], 'indices': [r['index_name'] for r in (report.get('primary_leaders') or [])[:3] + (report.get('primary_laggards') or [])[:3]]}).mappings().all()
    leaders = {r['index_name'] for r in report.get('primary_leaders', [])}
    result = []
    for row in rows:
        if not all(row[k] and row[k] > 0 for k in ('prior_close', 'index_prior', 'nifty_prior')):
            continue
        stock_return = float(row['close']/row['prior_close']-1)*100
        index_return = float(row['index_close']/row['index_prior']-1)*100
        nifty_return = float(row['nifty_close']/row['nifty_prior']-1)*100
        result.append({'symbol': row['symbol'], 'sector': row['index_name'], 'side': 'BULLISH' if row['index_name'] in leaders else 'BEARISH', 'vs_nifty_pct': stock_return-nifty_return, 'vs_sector_pct': stock_return-index_return, 'as_of': as_of.isoformat()})
    # The same ordering convention as the website: leading constituents first
    # inside strong sectors and weakest constituents first in weak sectors.
    result.sort(key=lambda row: (-row['vs_nifty_pct'] if row['side']=='BULLISH' else row['vs_nifty_pct'], row['symbol']))
    return {'rows': result}


def weekly_gcd_messages(db, as_of: date, planning_day: date) -> list[str]:
    from app.services.telegram_alerts import _candidate_rows, _core_gcd, _fully_aligned, _participation, _signal_icon
    buckets = {"🟢 PRIORITY REVIEW": [], "🟡 PREPARE & TRACK": [], "⚪ HISTORICAL WATCH": []}
    end = planning_day + timedelta(days=13)
    candidates = _candidate_rows(db, as_of)
    unique = {}
    for row in candidates:
        cycle = row.get("cycle") or {}
        start = cycle_start(cycle, as_of)
        if start is None:
            continue
        if not planning_day <= start <= end:
            continue
        key = (row.get("symbol"), start, cycle.get("direction"))
        unique[key] = row
    for row in sorted(unique.values(), key=lambda r: (-float((r.get('cycle') or {}).get('win_rate_pct') or 0), -float(r.get('priority') or 0))):
        cycle = row["cycle"]
        positives, negative = _participation(row)
        participation = row.get('participation') or {}
        liquid = float((participation.get('liquidity') or {}).get('avg_turnover_20d') or 0) >= 10_000_000
        flow_aligned = (participation.get('obv') or {}).get('trend') == 'RISING' and (participation.get('delivery') or {}).get('trend') in {'RISING', 'STABLE'}
        delivery_current = str((participation.get('delivery') or {}).get('data_as_of')) == as_of.isoformat()
        priority = _core_gcd(row) and _fully_aligned(row) and positives >= 3 and not negative and liquid and flow_aligned and delivery_current
        bucket = "🟢 PRIORITY REVIEW" if priority else "🟡 PREPARE & TRACK" if _core_gcd(row) else "⚪ HISTORICAL WATCH"
        technical, participation = row.get("technical") or {}, row.get("participation") or {}
        checks = {"Daily": (technical.get("daily") or {}).get("cycle_alignment"), "Weekly": (technical.get("weekly") or {}).get("cycle_alignment"), "Seasonality": (row.get("seasonality") or {}).get("status"), "Delivery": (participation.get("delivery") or {}).get("trend"), "OBV": (participation.get("obv") or {}).get("trend")}
        start = cycle_start(cycle, as_of)
        risk = row.get("risk_profile") or cycle.get("risk_profile") or {}
        card = "\n".join([
            f"• {row.get('symbol')} · ₹{(technical.get('daily') or {}).get('close', '—')} · {row.get('sector') or 'Sector unavailable'} · {row.get('industry') or 'Industry unavailable'}",
            f"{cycle.get('direction')} · {dated(start)} · {'Next 7D' if (start-planning_day).days < 7 else 'Following 7D'}",
            f"{cycle.get('sample_years')}Y · {cycle.get('win_rate_pct')}% historical win · median {cycle.get('median_return_pct', '—')}% · avg {cycle.get('average_return_pct', '—')}%",
            " · ".join(f"{name} {_signal_icon(value)} {value or 'Unavailable'}" for name, value in checks.items()),
            f"Delivery as of {dated((participation.get('delivery') or {}).get('data_as_of'))} · 20D turnover ₹{float((participation.get('liquidity') or {}).get('avg_turnover_20d') or 0):,.0f}",
            f"Validation: {(row.get('validation') or cycle.get('validation') or {}).get('status', 'Unavailable')} · Worst adverse {risk.get('worst_adverse_pct', '—')}% · Risk {risk.get('status', 'Unavailable')}",
            "Next check: " + ("review chart confirmation" if priority else ", ".join(f"{name}: {value or 'Unavailable'}" for name, value in checks.items() if value not in {'ALIGNED', 'RISING', 'STABLE'}) or "review participation / market regime"),
        ])
        if bucket == '⚪ HISTORICAL WATCH':
            card = f"• {row.get('symbol')} · {row.get('sector') or 'Sector unavailable'} · {cycle.get('direction')} {dated(start)} · {cycle.get('win_rate_pct')}% win · {cycle.get('sample_years')}Y · median {cycle.get('median_return_pct', '—')}% · /gcd {row.get('symbol')}"
        buckets[bucket].append((str(row.get('sector') or 'Sector unavailable'), card))
    sections = []
    for label, cards in buckets.items():
        sections.append(f"{label} · {len(cards)} cycles")
        sections.extend(theme_sections(cards))
    return split_messages(f"🗓 TradON • Weekend GCD · {dated(planning_day)} to {dated(end)}", sections, as_of)


def monthly_messages(target: date, as_of: date) -> list[str]:
    from app.services.telegram_gcd_queries import _planner_liquidity_tier, _planner_priority_key
    workspace = get_monthly_seasonality_universe(target.month, min_years=1)
    from app.engines.research.seasonality import _load_seasonal_window
    candidates = workspace.get("matches") or []
    # Reuse the Radar's bounded, bulk daily history reader rather than
    # opening a separate all-history database query for every stock.
    from app.engines.data.jobs.compute_gcd_cycle_radar import _histories
    snapshots = {}
    symbols = [r['symbol'] for r in candidates]
    for start in range(0, len(symbols), 80):
        histories, _, _ = _histories(symbols[start:start + 80])
        for symbol, history in histories.items():
            snapshots[symbol] = stock_snapshot(symbol, history)
    windows = _load_seasonal_window([r['symbol'] for r in candidates], target.month)
    sections = [f"Target: {target:%B %Y} · {len(candidates)} stocks\nCompleted monthly history through: {dated(workspace.get('history_through'))}"]
    groups = {"🟢 MOST PRIORITY": [], "🟡 PREPARE & TRACK": [], "📈 BULLISH F&O": [], "📉 BEARISH F&O": [], "📚 REMAINING MATCHES": []}
    continuity = []
    for item in sorted(candidates, key=_planner_priority_key):
        liquidity = _planner_liquidity_tier(item)
        snapshot = snapshots.get(item['symbol'], {'as_of': None, 'technical': {}, 'delivery': {}, 'structure': {}})
        fresh = snapshot.get('as_of') == as_of.isoformat()
        delivery = snapshot['delivery']
        technical = snapshot['technical']
        aligned = fresh and all((technical.get(t) or {}).get('cycle_alignment') == 'ALIGNED' for t in ('daily', 'weekly')) and all((snapshot.get('structure') or {}).get(t) == 'bullish' for t in ('daily', 'weekly'))
        flow = delivery.get('data_as_of') == as_of.isoformat() and delivery.get('baseline_trend') in {'RISING', 'STABLE'} and (delivery.get('obv') or {}).get('trend') == 'RISING'
        edge = (item.get('win_rate') or 0) >= 70 and (item.get('median_return') or 0) > 0 and (item.get('avg_return') or 0) >= 5 and (item.get('years') or 0) >= 3
        eligible = (item.get('fno') or {}).get('eligible')
        bucket = '🟢 MOST PRIORITY' if edge and liquidity == 'LIQUID' and aligned and flow else '🟡 PREPARE & TRACK' if edge and liquidity == 'LIQUID' else '📉 BEARISH F&O' if eligible and (item.get('avg_return') or 0) < 0 else '📈 BULLISH F&O' if eligible and (item.get('avg_return') or 0) > 0 else '📚 REMAINING MATCHES'
        gcd = item.get('gcd') or {}
        gcd_reference = date.fromisoformat(gcd['data_as_of']) if gcd.get('data_as_of') else as_of
        gcd_start = cycle_start(gcd, gcd_reference)
        overlap = bool(gcd_start and gcd_start.strftime('%Y-%m') == target.strftime('%Y-%m'))
        gaps = []
        if not aligned: gaps.append('Daily/Weekly confirmation')
        if not flow: gaps.append('Delivery/OBV confirmation')
        if liquidity != 'LIQUID': gaps.append('liquidity review')
        card = "\n".join([
            f"• {item['symbol']} · ₹{(item.get('price') or {}).get('close', '—')} · {item.get('sector') or 'Sector unavailable'} · {liquidity}",
            f"{item.get('years')}Y · {item.get('win_rate')}% win · avg {item.get('avg_return')}% · median {item.get('median_return')}% · worst {item.get('worst_return')}%",
            f"Price as of {dated(snapshot.get('as_of'))} · Delivery as of {dated(delivery.get('data_as_of'))}",
            f"Daily {(technical.get('daily') or {}).get('trend') or 'Unavailable'} / Weekly {(technical.get('weekly') or {}).get('trend') or 'Unavailable'} · Delivery {delivery.get('baseline_trend', 'Unavailable')} / OBV {(delivery.get('obv') or {}).get('trend', 'Unavailable')}",
            f"Delivery 5D/20D {delivery.get('avg_5d_pct', '—')}% / {delivery.get('avg_20d_pct', '—')}% · Volume {(delivery.get('volume') or {}).get('vs_own_20d', '—')}×",
            f"F&O {'eligible' if eligible else 'not confirmed'} · membership as of {dated((item.get('fno') or {}).get('data_as_of'))}",
            f"GCD {gcd.get('state', 'Unavailable')} · {dated(gcd_start)} · GCD data as of {dated(gcd.get('data_as_of'))}",
            f"Target-month GCD overlap: {'Yes' if overlap else 'Not confirmed'} · seasonal history {'positive' if (item.get('avg_return') or 0) > 0 else 'mixed/negative'}",
            'Next check: ' + (', '.join(gaps) or 'review live chart confirmation'),
        ])
        if bucket == '📚 REMAINING MATCHES':
            # Complete reference universe in compact rows: a detailed card
            # remains available via /research SYMBOL on the same phone.
            card = f"• {item['symbol']} · {item.get('win_rate')}% win · avg {item.get('avg_return')}% · median {item.get('median_return')}% · {item.get('years')}Y · {liquidity} · /research {item['symbol']}"
        groups[bucket].append((str(item.get('sector') or 'Sector unavailable'), card))
        seasonal = windows.get(item['symbol'], [])
        if len(seasonal) == 3 and all((m.get('avg_return') or 0) > 0 and (m.get('median_return') or 0) > 0 for m in seasonal):
            continuity.append(f"• {item['symbol']} · " + ' / '.join(f"{calendar.month_abbr[m['month']]} {m.get('avg_return')}% avg · {m.get('win_rate')}% win · {m.get('years')}Y" for m in seasonal))
    for label, cards in groups.items():
        sections.append(f"{label} · {len(cards)} stocks")
        sections.extend(theme_sections(cards))
    # Cross-reference lists contain names only. Each stock's full evidence
    # card appears above once, while F&O and liquidity remain easy to find.
    for label, predicate in (
        ('📈 BULLISH F&O INDEX', lambda r: (r.get('fno') or {}).get('eligible') and (r.get('avg_return') or 0) > 0),
        ('📉 BEARISH F&O INDEX', lambda r: (r.get('fno') or {}).get('eligible') and (r.get('avg_return') or 0) < 0),
        ('💧 HIGH LIQUIDITY', lambda r: _planner_liquidity_tier(r) == 'LIQUID'),
        ('💧 MEDIUM LIQUIDITY', lambda r: _planner_liquidity_tier(r) == 'SECONDARY'),
        ('⚪ LOW / UNVERIFIED LIQUIDITY', lambda r: _planner_liquidity_tier(r) == 'LOWLIQ'),
    ):
        names = sorted(r['symbol'] for r in candidates if predicate(r))
        sections.append(f'{label} · {len(names)} stocks')
        sections.extend(' · '.join(names[i:i+30]) for i in range(0, len(names), 30))
    sections.append(f"🗓 3-MONTH CONTINUITY · {len(continuity)} stocks")
    sections.extend(continuity)
    return split_messages(f"📅 TradON • {target:%B %Y} Seasonality Planner", sections, as_of)


def stored_monthly_messages(db, target: date, as_of: date) -> list[str]:
    """Freeze one presentation per planning month for stable delivery retries."""
    from uuid import uuid4
    from sqlalchemy import select
    from sqlalchemy.dialects.postgresql import insert
    from app.db.models.market_report import MarketReport
    kind = 'TELEGRAM_SEASONALITY'
    existing = db.scalar(select(MarketReport).where(MarketReport.report_kind == kind, MarketReport.market_date == target))
    if existing:
        return existing.payload['messages']
    messages = monthly_messages(target, as_of)
    db.execute(insert(MarketReport).values(
        report_id=str(uuid4()), report_kind=kind, market_date=target, status='COMPLETED',
        payload={'messages': messages, 'source_as_of': as_of.isoformat()},
    ).on_conflict_do_nothing(constraint='uq_market_report_kind_date'))
    db.commit()
    saved = db.scalar(select(MarketReport).where(MarketReport.report_kind == kind, MarketReport.market_date == target))
    return saved.payload['messages']


def watchlist_changes(db, token: str | None, as_of: date) -> dict:
    from app.services.telegram_alerts import _deliver_event, get_or_create_market_pulse_policy
    from app.services.telegram_intraday_monitor import load_state
    from app.services.watchlist_review_image import render_watchlist_review
    from types import SimpleNamespace

    base_policy = get_or_create_market_pulse_policy(db)
    policy = SimpleNamespace(personal_enabled=base_policy.personal_enabled, group_enabled=False)
    if not token or not base_policy.enabled or not base_policy.personal_enabled:
        return {"status": "SKIPPED", "reason": "Telegram unavailable or personal policy disabled"}
    scope = f"watchlist-review:{as_of}"
    saved = load_state(db, scope)
    if not saved:
        symbols = db.execute(text('SELECT symbol FROM india.manual_watchlist_items ORDER BY symbol')).scalars().all()
        report = {"as_of":dated(as_of),"total":len(symbols),"checked":0,"pending":0,
                  "unchanged":0,"new_baselines":0,"changes":[]}
        states = {}
        for symbol in symbols:
            snapshot = stock_snapshot(symbol)
            if snapshot.get("as_of") != as_of.isoformat():
                report["pending"] += 1
                continue
            technical, delivery = snapshot['technical'], snapshot['delivery']
            state = {t: (technical.get(t) or {}).get('cycle_alignment', 'UNAVAILABLE') for t in ('daily', 'weekly')}
            state.update({"daily_structure": (snapshot.get('structure') or {}).get('daily', 'insufficient'), "weekly_structure": (snapshot.get('structure') or {}).get('weekly', 'insufficient')})
            state.update({"delivery": delivery.get('baseline_trend', 'UNAVAILABLE') if delivery.get('data_as_of') == as_of.isoformat() else 'UNAVAILABLE', "obv": (delivery.get('obv') or {}).get('trend', 'UNAVAILABLE')})
            state['confirmation'] = 'SUPPORTING' if all(state[t] == 'ALIGNED' for t in ('daily', 'weekly')) and state['delivery'] in {'RISING', 'STABLE'} and state['obv'] == 'RISING' else 'CONFLICTING' if any(state[t] == 'CONFLICTING' for t in ('daily', 'weekly')) else 'WAITING'
            prior = db.execute(text("SELECT as_of_date,payload FROM india.telegram_watchlist_state WHERE symbol=:symbol"),
                               {"symbol":symbol}).mappings().first()
            report["checked"] += 1
            if prior and prior["as_of_date"] >= as_of:
                report["unchanged"] += 1
                continue
            states[symbol] = state
            changes = [{"field":key,"before":prior["payload"].get(key,"UNAVAILABLE"),"after":value}
                       for key,value in state.items() if prior and prior["payload"].get(key)!=value]
            if changes:
                report["changes"].append({"symbol":symbol,"previous_date":dated(prior["as_of_date"]),"fields":changes})
            elif prior is None:
                report["new_baselines"] += 1
            else:
                report["unchanged"] += 1
        saved = {"report":report,"states":states}
        # Freeze the exact image payload before any recipient receives it.
        db.execute(text("""INSERT INTO india.telegram_monitor_state(scope,payload,updated_at)
            VALUES(:scope,CAST(:payload AS jsonb),CURRENT_TIMESTAMP) ON CONFLICT(scope) DO NOTHING"""),
            {"scope":scope,"payload":json.dumps(saved)})
        db.commit()
        saved = load_state(db, scope)
    report = saved["report"]
    events = []
    if report["changes"]:
        pages = render_watchlist_review(report)
        # Telegram accepts at most ten pages per album. Preserve every page in
        # independently deduplicated parts when a large watchlist exceeds this.
        for offset in range(0,len(pages),10):
            batch=pages[offset:offset+10]
            result = _deliver_event(
                db,token,policy,event_key=f"watchlist-review:{as_of}:part:{offset//10}",
                category="WATCHLIST_STRUCTURE_CHANGE",
                message=f"TradON · Watchlist Review\nData as of: {dated(as_of)} · {len(report['changes'])} stocks changed",
                **({"album":batch} if len(batch)>1 else {"photo":batch[0]}),
            )
            events.append(result)
            if result["failed"] or not (result["sent"] or result["skipped"]):
                return {"status":"RETRY","events":events}
    for symbol,state in saved["states"].items():
        db.execute(text("""INSERT INTO india.telegram_watchlist_state(symbol,as_of_date,payload)
            VALUES(:symbol,:day,CAST(:payload AS jsonb)) ON CONFLICT(symbol)
            DO UPDATE SET as_of_date=EXCLUDED.as_of_date,payload=EXCLUDED.payload
            WHERE india.telegram_watchlist_state.as_of_date < EXCLUDED.as_of_date"""),
            {"symbol":symbol,"day":as_of,"payload":json.dumps(state)})
    db.commit()
    return {"status":"READY","baselines":report["new_baselines"],"events":events,
            "checked":report["checked"],"pending":report["pending"]}


def dispatch_weekend(db, token: str | None, now: datetime | None = None) -> dict:
    from app.services.telegram_alerts import _deliver_event, get_or_create_market_pulse_policy, _compose_market_pulse_stale_status
    from app.db.models.gcd_cycle_radar import GcdCycleRadarRun
    from sqlalchemy import func, select
    now = (now or datetime.now(INDIA_TIME)).astimezone(INDIA_TIME)
    if now.weekday() != 5:
        return {'status': 'SKIPPED', 'reason': 'Saturday planner only'}
    freshness = market_source_freshness(now)
    policy = get_or_create_market_pulse_policy(db)
    if not token or not policy.enabled:
        return {'status': 'SKIPPED', 'reason': 'Telegram unavailable or policy disabled'}
    as_of_raw = freshness.get('latest_price_date')
    as_of = date.fromisoformat(as_of_raw) if as_of_raw else None
    radar_date = db.scalar(select(func.max(GcdCycleRadarRun.as_of_date)))
    if not freshness.get('fresh') or radar_date != as_of:
        freshness['reason'] = freshness.get('reason') or 'GCD Radar has not completed for the verified close.'
        messages = [_compose_market_pulse_stale_status(freshness, now.date())]
    else:
        messages = weekly_gcd_messages(db, as_of, now.date())
    if not freshness.get('fresh') or radar_date != as_of:
        events = [_deliver_event(db, token, policy, event_key=f'gcd-weekend:{now.date()}:{i}', category='GCD_WEEKEND_PLANNER', message=m) for i, m in enumerate(messages, 1)]
        return {'status': 'DATA_PENDING', 'events': events}
    from app.services.telegram_intraday_monitor import load_state, save_state
    from app.services.planner_media import deliver_planner
    scope=f'planner-weekend-source:{now.date()}'
    frozen=load_state(db,scope)
    if not frozen:
        frozen={'messages':messages,'as_of':str(as_of)};save_state(db,scope,frozen)
    return deliver_planner(db,token,policy,messages=frozen['messages'],title='Saturday GCD Planner',
        subtitle=f"Plan {dated(now.date())} to {dated(now.date()+timedelta(days=13))} | Data as of {dated(frozen['as_of'])}",
        key=f'gcd-weekend-pdf:{now.date()}',category='GCD_WEEKEND_PLANNER',legacy_prefix=f'gcd-weekend:{now.date()}:',cream=True)
