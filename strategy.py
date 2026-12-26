"""Trend-following strategy for the crypto futures prop-firm bot.

Uses EMA crossover + RSI filter for entries, ATR-based stop, and a fixed
risk:reward take-profit. Designed for CONSISTENT small wins with tight risk —
the profile that passes a prop-firm evaluation (never breach daily loss/drawdown).
"""
from __future__ import annotations
from dataclasses import dataclass


@dataclass
class Signal:
    action: str          # "LONG" | "SHORT" | "FLAT"
    entry: float
    stop: float
    target: float
    reason: str


class TrendStrategy:
    def __init__(self, cfg: dict):
        s = cfg.get("strategy", {})
        self.ema_fast = int(s.get("ema_fast", 20))
        self.ema_slow = int(s.get("ema_slow", 50))
        self.rsi_period = int(s.get("rsi_period", 14))
        self.rsi_os = float(s.get("rsi_oversold", 30))
        self.rsi_ob = float(s.get("rsi_overbought", 70))
        self.atr_stop_mult = float(s.get("atr_stop_mult", 2.0))
        self.tp_rr = float(s.get("take_profit_rr", 2.0))

    def ema(self, closes: list[float], period: int) -> float:
        if len(closes) < period:
            return closes[-1] if closes else 0.0
        k = 2.0 / (period + 1)
        e = closes[0]
        for c in closes[1:]:
            e = c * k + e * (1 - k)
        return e

    def rsi(self, closes: list[float], period: int) -> float:
        if len(closes) < period + 1:
            return 50.0
        gains = losses = 0.0
        for i in range(1, period + 1):
            ch = closes[i] - closes[i - 1]
            if ch >= 0:
                gains += ch
            else:
                losses -= ch
        if losses == 0:
            return 100.0
        rs = (gains / period) / (losses / period)
        return 100.0 - 100.0 / (1.0 + rs)

    def atr(self, highs, lows, closes, period: int) -> float:
        if len(closes) < period + 1:
            return 0.0
        trs = []
        for i in range(1, len(closes)):
            tr = max(highs[i] - lows[i],
                     abs(highs[i] - closes[i - 1]),
                     abs(lows[i] - closes[i - 1]))
            trs.append(tr)
        return sum(trs[-period:]) / period

    def evaluate(self, closes, highs, lows) -> Signal | None:
        """Return a trade signal or None (no trade)."""
        if len(closes) < self.ema_slow + 2:
            return None
        ema_f = self.ema(closes, self.ema_fast)
        ema_s = self.ema(closes, self.ema_slow)
        rsi = self.rsi(closes, self.rsi_period)
        atr = self.atr(highs, lows, closes, self.atr_period())
        price = closes[-1]
        if atr <= 0:
            return None
        stop_dist = self.atr_stop_mult * atr
        # LONG: fast EMA above slow + RSI confirms momentum (not overbought-blocked)
        if ema_f > ema_s and rsi > 50.0:
            return Signal("LONG", price, price - stop_dist, price + stop_dist * self.tp_rr,
                          f"ema_f>{ema_s:.0f} rsi={rsi:.0f}")
        # SHORT: fast EMA below slow + RSI confirms momentum
        if ema_f < ema_s and rsi < 50.0:
            return Signal("SHORT", price, price + stop_dist, price - stop_dist * self.tp_rr,
                          f"ema_f<{ema_s:.0f} rsi={rsi:.0f}")
        return None

    def atr_period(self) -> int:
        return int(self.atr_stop_mult) * 7  # ATR period proxy
