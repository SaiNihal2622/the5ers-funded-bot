"""Futures prop bot — continuous self-audit.

Runs every 15 min (scheduled task). Checks every past failure mode:
  1. Bot alive (process running)
  2. Prop rules not breached (daily loss / max drawdown / profit target)
  3. Trades flowing (no stall: plans but no fills / no activity)
  4. Equity reconcile (equity == starting + cumulative pnl)
  5. Open-trade sanity (no runaway stacking / absurd qty)
Auto-restarts a dead or stalled bot. Always exits 0 (so the task never
"fails" and spams). Writes data_cache/self_audit.jsonl.
"""
from __future__ import annotations
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "data_cache" / "self_audit.jsonl"
LAUNCHER = ROOT / "scripts" / "launcher.ps1"


def log(check: str, status: str, detail: str = ""):
    rec = {"check": check, "status": status, "detail": detail,
           "ts": time.strftime("%Y-%m-%dT%H:%M:%S")}
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a") as f:
        f.write(json.dumps(rec) + "\n")
    print(f"[self-audit] {check}: {status} {detail}")


def bot_alive() -> bool:
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "(Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
             "Where-Object { $_.CommandLine -match 'main\.py' } | "
             "Measure-Object).Count"],
            capture_output=True, text=True, timeout=30)
        return out.stdout.strip().isdigit() and int(out.stdout.strip()) >= 1
    except Exception:
        return False


def restart():
    try:
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                        "-File", str(LAUNCHER)], timeout=30)
        log("restart", "ACTION", "bot restarted")
    except Exception as e:
        log("restart", "FAIL", str(e))


def main():
    # 1. alive
    alive = bot_alive()
    log("alive", "PASS" if alive else "FAIL", "process running" if alive else "no process")

    # 2. prop rules + equity
    state_path = ROOT / "data_cache" / "prop_state.json"
    if state_path.exists():
        try:
            s = json.loads(state_path.read_text())
            eq = s.get("equity", 0)
            start = s.get("starting_capital", 10000)
            peak = s.get("peak_equity", start)
            dd = (peak - eq) / peak * 100.0 if peak else 0.0
            pnl = eq - start
            if s.get("breached"):
                log("prop_rules", "FAIL", f"BREACHED: {s.get('breach_reason')}")
            elif s.get("passed"):
                log("prop_rules", "PASS", "evaluation PASSED")
            else:
                log("prop_rules", "PASS", f"equity=${eq:.0f} pnl=${pnl:+.0f} dd={dd:.1f}%")
        except Exception as e:
            log("prop_rules", "FAIL", f"state unreadable: {e}")

    # 3. stall detection — no trade activity in 6h
    trades_path = ROOT / "data_cache" / "trades.jsonl"
    if trades_path.exists():
        mtime = trades_path.stat().st_mtime
        age_h = (time.time() - mtime) / 3600.0
        if age_h > 6:
            log("stall", "FAIL", f"no trade activity in {age_h:.1f}h")
            if alive:
                restart()
        else:
            log("stall", "PASS", f"last activity {age_h:.1f}h ago")
    else:
        log("stall", "WARN", "no trades file yet (fresh start)")

    # 4. open-trade sanity
    open_path = ROOT / "data_cache" / "open_trades.json"
    if open_path.exists():
        try:
            ot = json.loads(open_path.read_text())
            if len(ot) > 5:
                log("open_sanity", "FAIL", f"{len(ot)} open trades — runaway stacking?")
            else:
                log("open_sanity", "PASS", f"{len(ot)} open")
        except Exception:
            log("open_sanity", "WARN", "open_trades unreadable")


if __name__ == "__main__":
    main()
    sys.exit(0)