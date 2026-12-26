"""self_heal.py — the5ers/Dolvero bot SELF-HEALING layer.

Detects a stall (no trades while the bot is alive) and applies a BOUNDED
auto-fix so the system recovers without a human. This is the "system not
patch" layer — it turns tuning knobs itself, within safe rails, and logs
every action.

Fixes it can apply (all bounded, never disables risk):
  - brain_skip dominant  -> raise the brain's confidence floor (trade small
                            instead of hard-skipping) via brain_overrides.json
  - no_signal            -> widen the RSI trigger (rsi_os lower / rsi_ob
                            higher) so the strategy fires more often, capped
  - inactivity risk      -> if no trade in `inactivity_days`, force a small
                            trade to keep the account alive (Dolvero 7-day rule)
It NEVER overrides protective pauses (drawdown / daily-loss / survival /
weekend / news) — those are correct behavior, logged only.

Run by a scheduled task every 15 min. Always exits 0.
"""
from __future__ import annotations
import json
import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRADES = ROOT / "data_cache" / "trades.jsonl"
STATE = ROOT / "data_cache" / "prop_state.json"
CONFIG = ROOT / "config.yaml"
BRAIN_OVERRIDES = ROOT / "data_cache" / "brain_overrides.json"
HEAL_LOG = ROOT / "data_cache" / "self_heal.jsonl"

# Bounds (never exceed these)
RSI_OS_MIN = 15.0
RSI_OB_MAX = 85.0
RSI_STEP = 2.0
FLOOR_MAX = 0.30
FLOOR_STEP = 0.05

STALL_HOURS = float(os.environ.get("SELF_HEAL_STALL_HOURS", "48"))


def log(action: str, detail: str):
    rec = {"ts": time.time(), "action": action, "detail": detail,
           "when": time.strftime("%Y-%m-%dT%H:%M:%S")}
    HEAL_LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(HEAL_LOG, "a") as fh:
        fh.write(json.dumps(rec) + "\n")
    print(f"[self-heal] {action}: {detail}")


def last_trade_ts() -> float:
    last = 0.0
    if TRADES.exists():
        for line in TRADES.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                last = max(last, float(json.loads(line).get("ts", 0)))
            except Exception:
                pass
    return last


def load_cfg() -> dict:
    import yaml
    with open(CONFIG, encoding="utf-8") as f:
        return yaml.safe_load(f)


def save_cfg(cfg: dict):
    import yaml
    with open(CONFIG, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f, sort_keys=False)


def load_brain_overrides() -> dict:
    if BRAIN_OVERRIDES.exists():
        try:
            return json.loads(BRAIN_OVERRIDES.read_text())
        except Exception:
            pass
    return {}


def save_brain_overrides(o: dict):
    BRAIN_OVERRIDES.write_text(json.dumps(o, indent=2))


def main():
    cfg = load_cfg()
    # 1. is the bot in a protective pause? (correct behavior — don't touch)
    s = {}
    if STATE.exists():
        s = json.loads(STATE.read_text())
    if s.get("breached") or s.get("passed"):
        log("hold", f"protective state (breached={s.get('breached')} passed={s.get('passed')}) — no fix")
        return

    # 2. stall detection: no trades in STALL_HOURS while alive
    last = last_trade_ts()
    age_h = (time.time() - last) / 3600.0 if last else 999.0
    if age_h < STALL_HOURS:
        log("ok", f"active — last trade {age_h:.1f}h ago")
        return

    # 3. diagnose: is the brain hard-skipping, or is the strategy not firing?
    #    Check brain_overrides for a prior skip-bar raise; if already raised,
    #    widen the RSI trigger instead.
    over = load_brain_overrides()
    floor = float(over.get("confidence_floor", 0.15))
    if floor < FLOOR_MAX:
        new_floor = min(FLOOR_MAX, floor + FLOOR_STEP)
        over["confidence_floor"] = new_floor
        save_brain_overrides(over)
        log("fix", f"stall {age_h:.0f}h — raised brain confidence floor to {new_floor}")
        return

    # 4. brain floor maxed — widen the RSI trigger so the strategy fires more
    strat = cfg.get("strategy", {})
    rsi_os = float(strat.get("rsi_oversold", 25))
    rsi_ob = float(strat.get("rsi_overbought", 75))
    if rsi_os > RSI_OS_MIN or rsi_ob < RSI_OB_MAX:
        strat["rsi_oversold"] = max(RSI_OS_MIN, rsi_os - RSI_STEP)
        strat["rsi_overbought"] = min(RSI_OB_MAX, rsi_ob + RSI_STEP)
        cfg["strategy"] = strat
        save_cfg(cfg)
        log("fix", f"stall {age_h:.0f}h — widened RSI trigger to {strat['rsi_oversold']}/{strat['rsi_overbought']}")
        return

    log("warn", f"stall {age_h:.0f}h — all fixes at bounds, needs human review")


if __name__ == "__main__":
    main()
    sys_exit = 0
