"""Survival engine — the "earn or die" layer for the futures prop bot.

Adapted from kotak-neo-bot and crypto-options-bot (2026-10-23).

The agent's PRIMARY metric is survival, not maximizing P&L. Only a fraction
of realized profit is redeployable; the rest is banked and locked out of new
positions. Kill switches are human-reset-only.

Mechanics (all deterministic, none left to model judgment):
- DEPLOYABLE = starting_capital + 40% of realized profit (40/60 split).
  The other 60% of profit is BANKED and locked out of new positions.
- SURVIVAL FLOOR = a hard equity floor. If equity < floor, the engine
  returns survival_mode=True and the brain must not open new positions.
- KILL SWITCH = once tripped (e.g. daily loss cap), only a human editing
  the state file can reset it. The LLM cannot re-arm itself.

State: data_cache/survival_state.json (atomic writes).
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data_cache"
STATE_PATH = DATA / "survival_state.json"

DEFAULT_POLICY = {
    "starting_capital": 2500.0,
    "redeploy_ratio": 0.40,          # 40% of realized profit redeployable
    "survival_floor_pct": 0.50,      # stop new positions if equity < 50% of start
    "daily_loss_cap_pct": 0.05,      # 5% daily loss trips the kill switch (prop rule)
    "kill_switch": False,            # human-reset-only
    "kill_switch_reason": "",
}

_LOCK = threading.Lock()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read_state() -> dict:
    if not STATE_PATH.exists():
        return {"policy": dict(DEFAULT_POLICY), "banked": 0.0,
                "realized_total": 0.0, "peak_equity": None,
                "last_update": None, "kill_switch_tripped_at": None}
    try:
        with open(STATE_PATH, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except Exception:
        return {"policy": dict(DEFAULT_POLICY), "banked": 0.0,
                "realized_total": 0.0, "peak_equity": None,
                "last_update": None, "kill_switch_tripped_at": None}


def _write_state(state: dict):
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2)
    tmp.replace(STATE_PATH)


def get_state() -> dict:
    with _LOCK:
        return _read_state()


def bank_profit(realized_pnl: float) -> dict:
    """Bank realized profit: 40% redeployable, 60% locked out of new positions.
    Returns the updated state."""
    with _LOCK:
        st = _read_state()
        st["realized_total"] = st.get("realized_total", 0.0) + realized_pnl
        st["banked"] = st.get("banked", 0.0) + realized_pnl * (1 - st["policy"]["redeploy_ratio"])
        st["last_update"] = _now_iso()
        _write_state(st)
        return st


def deployable_capital() -> float:
    """How much capital is available for new positions (start + 40% of profit)."""
    with _LOCK:
        st = _read_state()
        start = st["policy"]["starting_capital"]
        realized = st.get("realized_total", 0.0)
        return start + realized * st["policy"]["redeploy_ratio"]


def survival_mode(equity: float) -> tuple[bool, str]:
    """Is the account in survival mode (must not open new positions)?"""
    with _LOCK:
        st = _read_state()
        if st["policy"].get("kill_switch"):
            return True, f"KILL SWITCH: {st['policy'].get('kill_switch_reason', 'human reset required')}"
        floor = st["policy"]["starting_capital"] * st["policy"]["survival_floor_pct"]
        if equity < floor:
            return True, f"survival floor: equity ${equity:.0f} < ${floor:.0f}"
        return False, "ok"


def trip_kill_switch(reason: str):
    """Trip the kill switch (human-reset-only)."""
    with _LOCK:
        st = _read_state()
        st["policy"]["kill_switch"] = True
        st["policy"]["kill_switch_reason"] = reason
        st["kill_switch_tripped_at"] = _now_iso()
        _write_state(st)


def reset_kill_switch(reason: str = "operator reset"):
    """Human-only reset of the kill switch."""
    with _LOCK:
        st = _read_state()
        st["policy"]["kill_switch"] = False
        st["policy"]["kill_switch_reason"] = ""
        st["last_update"] = _now_iso()
        _write_state(st)


def check_daily_loss(equity: float, day_start_equity: float) -> str | None:
    """Trip the kill switch if daily loss exceeds the cap. Returns reason or None."""
    if day_start_equity <= 0:
        return None
    daily = (day_start_equity - equity) / day_start_equity * 100.0
    cap = DEFAULT_POLICY["daily_loss_cap_pct"] * 100.0
    if daily >= cap:
        trip_kill_switch(f"daily loss {daily:.1f}% >= {cap:.0f}% cap")
        return f"daily loss {daily:.1f}% tripped kill switch"
    return None
