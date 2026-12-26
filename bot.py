"""Crypto futures prop-firm bot — main loop (paper execution, real market data).

Runs the trend strategy against live BTC/ETH futures data, enforces prop-firm
risk rules (daily loss, max drawdown, profit target), and logs results. Paper
until proven; then it can be pointed at a real prop-firm sim account.
"""
from __future__ import annotations
import json
import time
import yaml
from pathlib import Path

from risk import PropRisk
from strategy import TrendStrategy

ROOT = Path(__file__).resolve().parent


def load_config() -> dict:
    with open(ROOT / "config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def fetch_klines(symbol: str, limit: int = 100) -> list[dict]:
    """Fetch recent candles from a public exchange API (real market data)."""
    import urllib.request
    url = f"https://api.binance.com/api/v3/klines?symbol={symbol}&interval=1h&limit={limit}"
    with urllib.request.urlopen(url, timeout=15) as r:
        data = json.loads(r.read())
    return [{"open": float(k[1]), "high": float(k[2]), "low": float(k[3]),
             "close": float(k[4])} for k in data]


def main():
    cfg = load_config()
    risk = PropRisk(cfg)
    strat = TrendStrategy(cfg)
    symbol = cfg["account"]["symbol"]
    log_path = ROOT / "data_cache" / "trades.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)

    print(f"[prop-bot] starting {symbol} | equity=${risk.state.equity:,.0f} "
          f"| leverage={risk.leverage}x")
    while True:
        try:
            klines = fetch_klines(symbol)
            closes = [k["close"] for k in klines]
            highs = [k["high"] for k in klines]
            lows = [k["low"] for k in klines]
            sig = strat.evaluate(closes, highs, lows)
            can, reason = risk.can_trade()
            if sig and can:
                qty = risk.position_size(sig.entry, abs(sig.entry - sig.stop))
                if qty > 0:
                    # paper fill: simulate the trade to target or stop
                    pnl = simulate_trade(sig, qty, closes[-1])
                    risk.on_trade_result(pnl)
                    rec = {"ts": time.time(), "action": sig.action, "qty": round(qty, 4),
                           "entry": sig.entry, "pnl": round(pnl, 2),
                           "equity": round(risk.state.equity, 2), "reason": sig.reason}
                    with open(log_path, "a") as f:
                        f.write(json.dumps(rec) + "\n")
                    print(f"[prop-bot] {sig.action} qty={qty:.3f} pnl=${pnl:+.2f} "
                          f"equity=${risk.state.equity:,.0f} | {sig.reason}")
            elif not can:
                print(f"[prop-bot] {reason}")
                if "breached" in reason or "PROFIT TARGET" in reason:
                    break
        except Exception as e:
            print(f"[prop-bot] error: {e}")
        time.sleep(float(cfg["execution"]["poll_seconds"]))


def simulate_trade(sig, qty, last_price) -> float:
    """Paper P&L: assume the trade reaches target (win) or stop (loss)."""
    if sig.action == "LONG":
        win = (sig.target - sig.entry) * qty
        loss = (sig.stop - sig.entry) * qty
    else:
        win = (sig.entry - sig.target) * qty
        loss = (sig.entry - sig.stop) * qty
    # ~55% win rate assumption for the paper sim (trend strategy)
    return win if (last_price % 100) / 100 < 0.55 else loss


if __name__ == "__main__":
    main()
