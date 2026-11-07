"""Exact-date membership from validated originals; never backfill today's list."""
from __future__ import annotations
import hashlib
import json
import os
import tempfile
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo
from app.domains.market_data.equity_sessions import EquitySessionPolicy, Membership


def snapshot_root() -> Path:
    return Path(os.environ.get('JOVADO_SESSION_ARCHIVE_DIR', str(Path.home() / 'Library/Application Support/JOVADO/data-archive/equity-sessions'))).expanduser()


def save_bod_membership(symbols: set[str], day: date, *, root: Path | None = None) -> None:
    if day != datetime.now(ZoneInfo('Asia/Kolkata')).date():
        raise ValueError('BOD snapshot can only describe its observation day')
    if not 100 <= len(symbols) <= 2000 or any(not s or s != s.upper() for s in symbols):
        raise ValueError('Incomplete BOD membership')
    members = sorted(symbols)
    body = {'date': day.isoformat(), 'source': 'upstox_nse_bod', 'symbols': members,
            'sha256': hashlib.sha256('\n'.join(members).encode()).hexdigest()}
    root = root or snapshot_root()
    root.mkdir(parents=True, exist_ok=True)
    path = root / f'bod-membership-{day.isoformat()}.json'
    with tempfile.NamedTemporaryFile(mode='w', dir=root, delete=False) as handle:
        handle.write(json.dumps(body, sort_keys=True))
        tmp = Path(handle.name)
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


class ArchivedMembershipResolver:
    def __init__(self, *, bod_root: Path | None = None, nse_roots: tuple[Path, ...] | None = None):
        self.bod_root = bod_root or snapshot_root()
        # The managed runtime is a copy; retain access to dated originals next
        # to the user-owned project config rather than losing their history.
        config_file = Path(os.environ.get('JOVADO_CONFIG_ENV_FILE', str(Path(__file__).resolve().parents[2] / '.env')))
        project_archive = config_file.resolve().parent.parent / 'data/equity-sessions'
        self.bod_roots = (self.bod_root,) if bod_root is not None else tuple(dict.fromkeys((self.bod_root, project_archive)))
        configured = os.environ.get('JOVADO_NSE_FNO_ARCHIVE_DIR')
        self.nse_roots = nse_roots if nse_roots is not None else (
            *((Path(configured).expanduser(),) if configured else ()),
            Path.home() / 'Library/Application Support/JOVADO/data-archive/nse',
            Path(__file__).resolve().parents[3] / 'data/nse-fno',
        )
        self._cache: dict[date, tuple[frozenset[str], str]] = {}

    def __call__(self, symbol: str, day: date) -> Membership:
        if day in self._cache:
            members, source = self._cache[day]
            return Membership(symbol.upper() in members, source)
        from app.engines.data.jobs.refresh_nse_fno_reference import parse_nse_fno_zip
        for root in self.nse_roots:
            path = root / f'nse-fno-bhavcopy-{day.isoformat()}.csv.zip'
            if not path.is_file():
                continue
            try:
                if path.stat().st_size > 32 * 1024 * 1024:
                    continue
                raw = path.read_bytes()
                rows = parse_nse_fno_zip(raw, day)
                members = frozenset(r['symbol'] for r in rows if r['instrument'] == 'STF')
                source = f'nse_fo_exact_date:{day}:{hashlib.sha256(raw).hexdigest()[:16]}'
                self._cache[day] = (members, source)
                return Membership(symbol.upper() in members, source)
            except (OSError, ValueError):
                continue
        for root in self.bod_roots:
            path = root / f'bod-membership-{day.isoformat()}.json'
            try:
                if path.stat().st_size > 200_000:
                    raise ValueError('Oversized membership snapshot')
                data = json.loads(path.read_text())
                members = data['symbols']
                if (data['date'] != day.isoformat() or data['source'] != 'upstox_nse_bod'
                        or not 100 <= len(members) <= 2000 or len(set(members)) != len(members)
                        or members != sorted(members) or any(not isinstance(s, str) or not s or s != s.upper() for s in members)
                        or data['sha256'] != hashlib.sha256('\n'.join(members).encode()).hexdigest()):
                    raise ValueError('Invalid dated membership')
                source = f'upstox_bod_exact_date:{day}:{data["sha256"][:16]}'
                self._cache[day] = (frozenset(members), source)
                return Membership(symbol.upper() in members, source)
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return Membership(None, f'exact_date_reference_unavailable:{day}')


def archived_session_policy() -> EquitySessionPolicy:
    return EquitySessionPolicy(ArchivedMembershipResolver())


def database_session_policy(db) -> EquitySessionPolicy:
    """Request-scoped dated evidence shared by Chart and Research acquisition."""
    from sqlalchemy import text
    from app.domains.market_data.equity_sessions import CAS_START
    resolver = ArchivedMembershipResolver()
    if not hasattr(db, 'execute'):
        return EquitySessionPolicy(resolver)
    try:
        complete = {r['date'] for r in db.execute(text('''
            SELECT date FROM india.fo_oi WHERE date >= :start GROUP BY date
            HAVING count(*) >= 10000 AND count(DISTINCT instrument) = 4
            AND count(DISTINCT instrument) FILTER (WHERE instrument IN ('STF','STO','IDF','IDO')) = 4
            AND count(DISTINCT symbol) FILTER (WHERE instrument = 'STF') >= 100
        '''), {'start': CAS_START}).mappings()}
        by_day: dict[date, set[str]] = {}
        for row in db.execute(text("SELECT DISTINCT date,symbol FROM india.fo_oi WHERE date >= :start AND instrument = 'STF'"), {'start': CAS_START}).mappings():
            if row['date'] in complete:
                by_day.setdefault(row['date'], set()).add(row['symbol'])
    except Exception:
        # No rollback/write here; missing evidence stays explicit.
        by_day = {}
    for day, members in by_day.items():
        resolver._cache[day] = (frozenset(members), f'nse_fo_db_exact_date:{day}:coverage_checked')
    today = datetime.now(ZoneInfo('Asia/Kolkata')).date()
    try:
        members = _current_bod(today)
        resolver._cache[today] = (members, f'upstox_bod_exact_date:{today}')
    except Exception:
        pass
    return EquitySessionPolicy(resolver)


@lru_cache(maxsize=2)
def _current_bod(day: date) -> frozenset[str]:
    from app.engines.data.upstox.instruments import fetch_nse_fno_underlying_symbols
    if day != datetime.now(ZoneInfo('Asia/Kolkata')).date():
        raise ValueError('Current BOD cannot describe historical membership')
    members = fetch_nse_fno_underlying_symbols()
    if not 100 <= len(members) <= 2000:
        raise ValueError('Incomplete current BOD membership')
    try:
        save_bod_membership(members, day)
    except OSError:
        pass  # In-memory exact-day evidence remains usable; no history claim.
    return frozenset(members)
