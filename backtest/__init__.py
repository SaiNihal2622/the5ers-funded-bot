"""Backtest engine — run the strategy on real historical data to get honest
trade outcomes (the same data the live bot will trade). This is the ground
truth that feeds the Monte Carlo prop-firm simulator.
"""
from __future__ import annotations
from dataclasses import dataclass

from data import fetch_klines, fetch_gold_klines
from strategy import TrendStrategy, MeanReversionStrategy


@dataclass
class BacktestResult:
    trades: list[dict]
    win_rate: float
    num_trades: int
    total_pnl: float
    max_drawdown_pct: float
    avg_win: float
    avg_loss: float
    profit_factor: float


def run_backtest(cfg: dict, symbol: str = None, interval: str = "1h",
                 limit: int = 500) -> BacktestResult:
    """Walk real candles, generate signals, settle stops/targets on the actual
    market path (using intra-bar high/low), and record each trade's outcome."""
    # prefer the singular symbol key (set by preflight per-symbol), else the
    # first of the plural list. CRITICAL: reading symbols[0] for every symbol
    # makes all backtests use the same data.
    symbol = symbol or cfg["account"].get("symbol") or (cfg["account"].get("symbols") or ["EURUSD=X"])[0]
    if symbol.upper().endswith("=X") or symbol.upper() in ("XAUUSD", "GOLD", "GC=F", "XAU", "HG=F", "SI=F", "ES=F", "NQ=F", "YM=F", "CL=F", "BTC-USD", "ETH-USD", "^GSPC", "^IXIC", "^NSEI", "^BSESN"):
        candles = fetch_gold_klines(interval, limit, symbol=symbol)
    else:
        candles = fetch_klines(symbol, interval, limit)
    strat = (MeanReversionStrategy(cfg)
             if cfg.get("strategy", {}).get("type", "trend") == "meanrev"
             else TrendStrategy(cfg))

    trades = []
    open_trade = None
    equity = float(cfg["account"]["starting_capital"])
    peak = equity
    max_dd = 0.0

    for i in range(30, len(candles)):
        window = candles[max(0, i - 200):i + 1]
        bar = candles[i]
        # settle an open trade on the real path using intra-bar high/low.
        # If both stop and target hit in one bar, assume STOP first (conservative).
        if open_trade is not None:
            action = open_trade["action"]
            if action == "LONG":
                loss_hit = bar.low <= open_trade["stop"]
                win_hit = (not loss_hit) and bar.high >= open_trade["target"]
            else:  # SHORT
                loss_hit = bar.high >= open_trade["stop"]
                win_hit = (not loss_hit) and bar.low <= open_trade["target"]
            if win_hit:
                pnl = abs(open_trade["target"] - open_trade["entry"]) * open_trade["qty"]
                open_trade.update(status="WON", pnl=round(pnl, 2))
                trades.append(open_trade)
                equity += pnl
                open_trade = None
            elif loss_hit:
                pnl = -abs(open_trade["stop"] - open_trade["entry"]) * open_trade["qty"]
                open_trade.update(status="LOST", pnl=round(pnl, 2))
                trades.append(open_trade)
                equity += pnl
                open_trade = None
        # generate a new signal (only if flat)
        if open_trade is None:
            sig = strat.evaluate(window)
            if sig:
                risk_pct = float(cfg["strategy"].get("risk_per_trade_pct", 0.5)) / 100.0
                qty = risk_pct * equity / (abs(sig.entry - sig.stop) or 1)
                open_trade = {"action": sig.action, "entry": sig.entry,
                              "stop": sig.stop, "target": sig.target,
                              "qty": round(qty, 6), "open_ts": candles[i].ts,
                              "close_ts": 0, "status": "OPEN", "pnl": 0.0}
        peak = max(peak, equity)
        dd = (peak - equity) / peak * 100.0
        max_dd = max(max_dd, dd)

    wins = [t for t in trades if t["status"] == "WON"]
    losses = [t for t in trades if t["status"] == "LOST"]
    wr = len(wins) / len(trades) * 100.0 if trades else 0.0
    aw = sum(t["pnl"] for t in wins) / len(wins) if wins else 0.0
    al = sum(t["pnl"] for t in losses) / len(losses) if losses else 0.0
    gross_win = sum(t["pnl"] for t in wins)
    gross_loss = abs(sum(t["pnl"] for t in losses))
    pf = gross_win / gross_loss if gross_loss > 0 else float("inf")

    return BacktestResult(trades=trades, win_rate=wr, num_trades=len(trades),
                          total_pnl=round(equity - cfg["account"]["starting_capital"], 2),
                          max_drawdown_pct=round(max_dd, 2), avg_win=round(aw, 2),
                          avg_loss=round(al, 2),
                          profit_factor=round(pf, 2) if pf != float("inf") else 999)