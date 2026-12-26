"""Crypto Futures Prop Bot — live dashboard. Self-contained, no deps beyond stdlib.
Serves on :8512, auto-refreshes every 2s. Reads prop_state.json + trades +
self-audit/tune logs. Single screen, dark theme.
"""
from __future__ import annotations
import json
import re
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = 8512


def read_json(p: Path, default=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default if default is not None else {}


def recent_trades(n=8):
    p = ROOT / "data_cache" / "trades.jsonl"
    rows = []
    if p.exists():
        for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                rows.append(json.loads(line))
            except Exception:
                pass
    return rows[-n:]


def tail_log(p: Path, n=6):
    if not p.exists():
        return []
    try:
        return p.read_text(encoding="utf-8", errors="ignore").splitlines()[-n:]
    except Exception:
        return []


def render():
    sym = "HG=F"
    try:
        raw = (ROOT / "config.yaml").read_text(encoding="utf-8")
        m = re.search(r"symbols:\s*\n\s*-\s*([\w^=.+-]+)", raw)
        if m:
            sym = m.group(1)
    except Exception:
        pass
    s = read_json(ROOT / "data_cache" / "prop_state.json")
    start = float(s.get("starting_capital", 10000))
    eq = float(s.get("equity", start))
    peak = float(s.get("peak_equity", start))
    pnl = eq - start
    pct = 100 * pnl / start if start else 0
    dd = 100 * (peak - eq) / peak if peak else 0
    trades = recent_trades()
    open_t = read_json(ROOT / "data_cache" / "open_trades.json", [])
    audit = tail_log(ROOT / "data_cache" / "self_audit.jsonl", 4)
    tune = tail_log(ROOT / "data_cache" / "tune.jsonl", 3)
    alerts = tail_log(ROOT / "data_cache" / "alerts.log", 8)

    open_rows = ""
    for t in open_t:
        open_rows += (f"<tr><td>{t.get('action')}</td><td>{t.get('entry',0):.0f}</td>"
                      f"<td>{t.get('stop',0):.0f}</td><td>{t.get('target',0):.0f}</td>"
                      f"<td>{t.get('qty',0):.4f}</td></tr>")
    if not open_rows:
        open_rows = "<tr><td colspan=5 class='dim'>flat</td></tr>"

    trade_rows = ""
    for t in trades:
        ts = datetime.fromtimestamp(t.get("ts", 0)).strftime("%m-%d %H:%M")
        p = float(t.get("pnl", 0))
        trade_rows += (f"<tr><td>{ts}</td><td>{t.get('action','?')}</td>"
                       f"<td>{t.get('reason','?')}</td>"
                       f"<td class='{'g' if p>=0 else 'r'}'>{p:+.2f}</td>"
                       f"<td>{t.get('equity',0):,.0f}</td></tr>")
    if not trade_rows:
        trade_rows = "<tr><td colspan=5 class='dim'>no trades yet</td></tr>"

    audit_rows = "".join(f"<div class='log {'warn' if 'FAIL' in l else ''}'>{l}</div>" for l in audit)
    tune_rows = "".join(f"<div class='log'>{l}</div>" for l in tune)
    alerts_rows = "".join(f"<div class='log'>{l}</div>" for l in alerts)

    breach = s.get("breached", False)
    passed = s.get("passed", False)
    status = "PASSED" if passed else ("BREACHED" if breach else "ACTIVE")

    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="refresh" content="2">
<title>Crypto Futures Prop Bot — Live</title>
<style>
:root{{--bg:#0d1117;--card:#161b22;--fg:#e6edf3;--muted:#8b949e;--g:#3fb950;--r:#f85149;--a:#58a6ff;--b:#30363d}}
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:var(--bg);color:var(--fg);font-family:Segoe UI,system-ui,sans-serif;padding:20px}}
h1{{font-size:20px;margin-bottom:4px}} .sub{{color:var(--muted);font-size:12px;margin-bottom:16px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin-bottom:16px}}
.card{{background:var(--card);border:1px solid var(--b);border-radius:8px;padding:14px}}
.card .label{{color:var(--muted);font-size:11px;text-transform:uppercase;letter-spacing:.5px}}
.card .val{{font-size:24px;font-weight:600;margin-top:4px}}
.g{{color:var(--g)}} .r{{color:var(--r)}} .a{{color:var(--a)}} .dim{{color:var(--muted)}}
h2{{font-size:14px;color:var(--muted);margin:16px 0 8px;text-transform:uppercase;letter-spacing:.5px}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th,td{{text-align:left;padding:6px 8px;border-bottom:1px solid var(--b)}}
th{{color:var(--muted);font-weight:500;font-size:11px;text-transform:uppercase}}
.log{{font-family:Consolas,monospace;font-size:11px;color:var(--muted);padding:2px 0}}
.log.warn{{color:var(--r)}}
</style></head><body>
<h1>Crypto Futures Prop Bot — Live Dashboard</h1>
<div class="sub">{sym} paper · auto-refresh 2s · {datetime.now():%Y-%m-%d %H:%M:%S} · status: <b class="{'g' if status=='ACTIVE' else 'r'}">{status}</b></div>
<div class="grid">
  <div class="card"><div class="label">Equity</div><div class="val">${eq:,.2f}</div></div>
  <div class="card"><div class="label">P&amp;L</div><div class="val {'g' if pnl>=0 else 'r'}">{'+' if pnl>=0 else ''}${pnl:,.2f} ({pct:+.1f}%)</div></div>
  <div class="card"><div class="label">Peak Equity</div><div class="val">${peak:,.2f}</div></div>
  <div class="card"><div class="label">Drawdown</div><div class="val {'g' if dd<5 else 'r'}">{dd:.1f}%</div></div>
  <div class="card"><div class="label">Trades Today</div><div class="val">{s.get('trades_today',0)}</div></div>
</div>
<h2>Open Trades</h2>
<table><tr><th>Side</th><th>Entry</th><th>Stop</th><th>Target</th><th>Qty</th></tr>{open_rows}</table>
<h2>Recent Trades</h2>
<table><tr><th>Time</th><th>Side</th><th>Exit</th><th>P&amp;L</th><th>Equity</th></tr>{trade_rows}</table>
<h2>Alerts</h2>{alerts_rows}
<h2>Self-Audit</h2>{audit_rows}
<h2>Self-Tune</h2>{tune_rows}
</body></html>"""


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = render().encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print(f"[futures-dashboard] http://localhost:{PORT}")
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()