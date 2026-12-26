"""Futures prop bot — daily report. Writes data_cache/daily_report.md."""
from __future__ import annotations
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    state_path = ROOT / "data_cache" / "prop_state.json"
    trades_path = ROOT / "data_cache" / "trades.jsonl"
    s = {}
    if state_path.exists():
        s = json.loads(state_path.read_text())
    start = s.get("starting_capital", 10000)
    eq = s.get("equity", start)
    pnl = eq - start
    pct = pnl / start * 100.0 if start else 0.0

    # count today's trades
    today = time.strftime("%Y-%m-%d")
    day_trades = 0
    day_pnl = 0.0
    if trades_path.exists():
        for line in trades_path.read_text().splitlines():
            try:
                t = json.loads(line)
                if time.strftime("%Y-%m-%d", time.localtime(t.get("ts", 0))) == today:
                    day_trades += 1
                    day_pnl += t.get("pnl", 0)
            except Exception:
                pass

    lines = [
        f"# Crypto Futures Prop Bot Daily Report — {time.strftime('%Y-%m-%d %H:%M')}",
        "",
        f"- **Account**: ${eq:,.2f} ({pct:+.1f}% vs ${start:,.0f} base)",
        f"- **Today**: {day_trades} trades, ${day_pnl:+.2f}",
        f"- **Peak equity**: ${s.get('peak_equity', start):,.2f}",
        f"- **Breached**: {s.get('breached', False)} | **Passed**: {s.get('passed', False)}",
        f"- **Trades today**: {s.get('trades_today', 0)}",
        "",
    ]
    out = ROOT / "data_cache" / "daily_report.md"
    out.write_text("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()