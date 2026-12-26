"""Futures prop bot — self-tuning. Re-validates the strategy via backtest +
Monte Carlo and adapts risk sizing to the CURRENT edge. This is the
self-evolution layer: if the edge degrades, risk shrinks to protect the
account; if it strengthens, risk can grow. Writes data_cache/tune.jsonl.
"""
from __future__ import annotations
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import yaml
from backtest import run_backtest
from sim import run_monte_carlo

CONFIG = ROOT / "config.yaml"
TUNE_LOG = ROOT / "data_cache" / "tune.jsonl"

# risk-per-trade bounds (never breach the account)
MIN_RISK = 0.2
MAX_RISK = 1.0
STEP = 0.1


def load_cfg():
    with open(CONFIG, encoding="utf-8") as f:
        return yaml.safe_load(f)


def save_cfg(cfg):
    with open(CONFIG, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f, sort_keys=False)


def main():
    cfg = load_cfg()
    try:
        bt = run_backtest(cfg)
        mc = run_monte_carlo(bt, cfg, trials=1000)
    except Exception as e:
        rec = {"ts": time.time(), "action": "error", "detail": str(e)}
        TUNE_LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(TUNE_LOG, "a") as f:
            f.write(json.dumps(rec) + "\n")
        print(f"[self-tune] error: {e}")
        return

    cur_risk = float(cfg["strategy"].get("risk_per_trade_pct", 0.5))
    new_risk = cur_risk
    action = "hold"

    # Adapt risk to the current edge
    if mc.pass_rate < 30:
        new_risk = max(MIN_RISK, cur_risk - STEP)
        action = "reduce"
    elif mc.pass_rate > 60 and bt.profit_factor > 1.2:
        new_risk = min(MAX_RISK, cur_risk + STEP)
        action = "increase"
    elif mc.pass_rate < 40:
        new_risk = max(MIN_RISK, cur_risk - STEP * 0.5)
        action = "trim"

    if new_risk != cur_risk:
        cfg["strategy"]["risk_per_trade_pct"] = round(new_risk, 2)
        save_cfg(cfg)

    rec = {"ts": time.time(), "action": action, "risk_pct": round(new_risk, 2),
           "pass_rate": mc.pass_rate, "pf": bt.profit_factor,
           "trades": bt.num_trades, "net": bt.total_pnl}
    TUNE_LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(TUNE_LOG, "a") as f:
        f.write(json.dumps(rec) + "\n")
    print(f"[self-tune] {action}: risk={new_risk}% P(pass)={mc.pass_rate}% "
          f"PF={bt.profit_factor} trades={bt.num_trades} net=${bt.total_pnl}")


if __name__ == "__main__":
    main()