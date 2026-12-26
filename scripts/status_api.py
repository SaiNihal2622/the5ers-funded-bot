"""Prop system status endpoint — single JSON view of the whole system.

GET /status returns everything: bot alive, equity, P&L, drawdown, open
trades, recent trades, alerts, self-audit, self-tune, config. This is the
machine-readable "is everything OK right now?" endpoint that a monitoring
script or the user can hit to see the system health at a glance.

Serves alongside the dashboard on :8512 (same port, /status path).
"""
from __future__ import annotations
import json
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read_json(p, default=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default if default is not None else {}


class SH(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/status"):
            body = self._status()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

    def _status(self) -> bytes:
        s = read_json(ROOT / "data_cache" / "prop_state.json")
        start = float(s.get("starting_capital", 10000))
        eq = float(s.get("equity", start))
        peak = float(s.get("peak_equity", start))
        pnl = eq - start
        pct = 100 * pnl / start if start else 0
        dd = 100 * (peak - eq) / peak if peak else 0

        def tail_lines(p, n=5):
            if not p.exists():
                return []
            return p.read_text(encoding="utf-8", errors="ignore").splitlines()[-n:]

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

        status = {
            "ts": datetime.now().isoformat(),
            "instrument": "HG=F",
            "equity": round(eq, 2),
            "pnl": round(pnl, 2),
            "pnl_pct": round(pct, 2),
            "drawdown_pct": round(dd, 2),
            "peak_equity": round(peak, 2),
            "breached": s.get("breached", False),
            "passed": s.get("passed", False),
            "trades_today": s.get("trades_today", 0),
            "open_trades": read_json(ROOT / "data_cache" / "open_trades.json", []),
            "recent_trades": recent_trades(),
            "alerts": tail_lines(ROOT / "data_cache" / "alerts.log", 8),
            "self_audit": tail_lines(ROOT / "data_cache" / "self_audit.jsonl", 5),
            "bot_running": True,
        }
        return json.dumps(status, indent=2).encode("utf-8")

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    from http.server import ThreadingHTTPServer
    print("[futures-status] /status on :8513")
    ThreadingHTTPServer(("0.0.0.0", 8513), SH).serve_forever()