"""Prop system monitor — watches the bot and fires alerts on every event.

This is the "you can see it live" layer. It tails the trade journal and
prop_state, and for every new trade writes a human-readable alert to
data_cache/alerts.log AND pushes a Windows toast notification (so you see
it pop up even with the dashboard in the background).

Runs as a scheduled task every 30s (hidden), mirroring the Kotak brain's
alert discipline. Reads an offset so each run only reports NEW events once.
"""
from __future__ import annotations
import json
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRADES = ROOT / "data_cache" / "trades.jsonl"
STATE = ROOT / "data_cache" / "prop_state.json"
ALERTS = ROOT / "data_cache" / "alerts.log"
OFFSET = ROOT / "data_cache" / ".monitor_offset"

def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def load_offset() -> int:
    try:
        return int(OFFSET.read_text().strip())
    except Exception:
        return 0

def save_offset(n: int):
    OFFSET.write_text(str(n))

def new_trades(n_seen: int) -> list[dict]:
    if not TRADES.exists():
        return []
    rows = []
    for line in TRADES.read_text(encoding="utf-8", errors="ignore").splitlines():
        try:
            rows.append(json.loads(line))
        except Exception:
            pass
    return rows[n_seen:], len(rows)

def toast(title: str, msg: str):
    """Windows toast via PowerShell (only fires on the user's desktop session)."""
    title = title.replace("'", "`'")
    msg = msg.replace("'", "`'")
    ps = (f"[Windows.UI.Notifications.ToastNotificationManager, "
          f"Windows.UI.Notifications, ContentType = WindowsRuntime] > $null; "
          f"[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, "
          f"ContentType = WindowsRuntime] > $null; "
          f"$t = New-Object Windows.UI.Notifications.ToastNotification; "
          f"$x = New-Object Windows.Data.Xml.Dom.XmlDocument; "
          f"$x.LoadXml('<toast><visual><binding template=\"ToastText02\">"
          f"<text id=\"1\">{title}</text><text id=\"2\">{msg}</text>"
          f"</binding></visual></toast>'); "
          f"$t.Content = $x; "
          f"[Windows.UI.Notifications.ToastNotificationManager]"
          f"::CreateToastNotifier('PropBot').Show($t)")
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                       timeout=10, capture_output=True)
    except Exception:
        pass

def main():
    n_seen = load_offset()
    new, total = new_trades(n_seen)
    if total < n_seen:  # journal reset/cleaned
        n_seen = 0
        new, total = new_trades(0)
    changed = False
    for t in new:
        ts = datetime.fromtimestamp(t.get("ts", 0)).strftime("%H:%M:%S")
        symbol = t.get("symbol", "?")
        action = t.get("action", "?")
        pnl = float(t.get("pnl", 0))
        reason = t.get("reason", "")
        equity = float(t.get("equity", 0))
        sign = "+" if pnl >= 0 else ""
        line = (f"[{now()}] {symbol} {action} CLOSED {reason} -> "
                f"P&L {sign}${pnl:.2f} | equity ${equity:,.0f}")
        ALERTS.parent.mkdir(parents=True, exist_ok=True)
        with open(ALERTS, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        toast(f"{symbol} {action} closed", f"{reason} -> {sign}${pnl:.2f}")
        print(line)
        changed = True
    # state change alerts (breach/pass) even without a trade
    if STATE.exists():
        s = json.loads(STATE.read_text())
        if s.get("breached") and not _last_state("breached"):
            msg = f"acCOUNT BREACHED: {s.get('breach_reason')}"
            with open(ALERTS, "a") as f:
                f.write(f"[{now()}] {msg}\n")
            toast("PropBot alert", msg)
        if s.get("passed") and not _last_state("passed"):
            with open(ALERTS, "a") as f:
                f.write(f"[{now()}] PASSED evaluation!\n")
            toast("PropBot", "EVALUATION PASSED 🎉")
    if new:
        save_offset(total)

def _last_state(key: str) -> bool:
    """Was the flag already true on the last check? (avoid re-alerting)."""
    p = ROOT / "data_cache" / ".monitor_state.json"
    try:
        return json.loads(p.read_text()).get(key, False)
    except Exception:
        return False

def _write_state(snap: dict):
    (ROOT / "data_cache" / ".monitor_state.json").write_text(json.dumps(snap))

if __name__ == "__main__":
    main()
    # persist last state flags for dedup
    try:
        st = json.loads(STATE.read_text())
    except Exception:
        st = {}
    (ROOT / "data_cache" / ".monitor_state.json").write_text(
        json.dumps({"breached": st.get("breached", False),
                    "passed": st.get("passed", False)}))