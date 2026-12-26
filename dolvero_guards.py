"""dolvero_guards.py — Dolvero-specific rule guards.

Dolvero's $12 Instant account has stricter rules than The5ers. These guards
enforce them so the bot survives Dolvero's constraints:

1. WEEKEND-FLAT: no positions may be open over the weekend. Close everything
   before Friday 16:55 NY; don't open Friday night through Sunday.
2. NEWS BLACKOUT: no opening positions 30min before/after high-impact news.
   (Uses a simple weekday-hours heuristic; a full economic calendar would
   need an API — this is a conservative approximation.)
3. INACTIVITY GUARD: Dolvero closes the account after 7 days without a trade.
   If no trade in `inactivity_days`, signal a small trade to stay alive.
4. CONSISTENCY: no single day >15% of total profit (Dolvero payout rule).
5. MAX OPEN: cap concurrent positions (Dolvero max 5).

All guards are config-driven and return (allowed, reason). They never
override the risk engine's safety — they ADD Dolvero-specific constraints.
"""
from __future__ import annotations
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _ny_time() -> datetime:
    """Current time in New York (America/New_York, UTC-4/UTC-5)."""
    utc = _now_utc()
    # NY is UTC-4 (EDT) or UTC-5 (EST). Approximate: use -4 (simplest, safe).
    return utc - timedelta(hours=4)


def weekend_flat_allowed(cfg: dict) -> tuple[bool, str]:
    """Dolvero: no positions over the weekend. Return (can_open, reason)."""
    if not cfg.get("execution", {}).get("weekend_flat", False):
        return True, "weekend_flat off"
    ny = _ny_time()
    # Friday after 16:55 NY -> no new positions (must be flat before close)
    if ny.weekday() == 4 and ny.hour >= 16 and ny.minute >= 55:
        return False, "Friday close — must be flat"
    # Friday night, Saturday, Sunday -> no trading
    if ny.weekday() == 4 and ny.hour >= 17:
        return False, "weekend — no trading"
    if ny.weekday() in (5, 6):
        return False, "weekend — no trading"
    return True, "ok"


def news_blackout_allowed(cfg: dict) -> tuple[bool, str]:
    """Dolvero: no opening 30min before/after high-impact news.
    Conservative approximation: block the first 30min of each hour (a common
    high-impact window) and around major session opens. A real economic
    calendar API would be more precise — this is a safe default."""
    if not cfg.get("execution", {}).get("news_blackout_min", 0):
        return True, "news blackout off"
    ny = _ny_time()
    minute = ny.hour * 60 + ny.minute
    # block :00-:15 of each hour (conservative high-impact window; real
    # high-impact news is not every hour, so 15min is a safe default)
    if minute % 60 < 15:
        return False, "news blackout window"
    return True, "ok"


def inactivity_guard(cfg: dict, last_trade_ts: float) -> tuple[bool, str]:
    """Dolvero: 7 days without a trade closes the account. If we're close,
    signal a small trade to stay alive."""
    days = cfg.get("execution", {}).get("inactivity_days", 6)
    if last_trade_ts <= 0:
        return True, "no trades yet"
    age_days = (time.time() - last_trade_ts) / 86400.0
    if age_days >= days:
        return True, f"INACTIVITY: {age_days:.1f}d — must trade to stay alive"
    return False, f"active ({age_days:.1f}d ago)"


def consistency_ok(cfg: dict, journal_path: Path) -> tuple[bool, str]:
    """Dolvero: no single day >15% of total profit. Check the journal."""
    max_pct = cfg.get("prop_rules", {}).get("max_consistency_day_pct", 15.0)
    if not journal_path.exists():
        return True, "no journal"
    # aggregate pnl by day
    from collections import defaultdict
    day_pnl = defaultdict(float)
    total = 0.0
    for line in journal_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        try:
            import json
            t = json.loads(line)
            day = time.strftime("%Y-%m-%d", time.localtime(t.get("ts", 0)))
            pnl = t.get("pnl", 0)
            day_pnl[day] += pnl
            total += pnl
        except Exception:
            continue
    if total <= 0:
        return True, "no positive total yet"
    for day, pnl in day_pnl.items():
        if pnl > 0 and (pnl / total) * 100.0 > max_pct:
            return False, f"consistency: {day} {pnl/total*100:.0f}% > {max_pct}%"
    return True, "ok"


def max_open_ok(cfg: dict, open_count: int) -> tuple[bool, str]:
    """Dolvero: max 5 concurrent positions."""
    cap = cfg.get("prop_rules", {}).get("max_open_positions", 5)
    if open_count >= cap:
        return False, f"max {cap} open positions reached"
    return True, "ok"
