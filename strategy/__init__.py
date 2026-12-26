"""Strategy layer — produces trade signals from features.

Follows the options bot's strategy-service pattern: a strategy is a pure,
testable object that takes market context and returns a TradePlan/signal.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Optional

from data import Indicators


@dataclass
class Signal:
    action: str        # "LONG" | "SHORT" | "FLAT"
    entry: float
    stop: float
    target: float
    reason: str

    def to_leg(self) -> dict:
        return {"action": self.action, "entry": self.entry,
                "stop": self.stop, "target": self.target, "reason": self.reason}


class TrendStrategy:
    """EMA-crossover + RSI-momentum + ATR-stop trend follower."""

    def __init__(self, cfg: dict):
        s = cfg.get("strategy", {})
        self.ema_fast = int(s.get("ema_fast", 20))
        self.ema_slow = int(s.get("ema_slow", 50))
        self.rsi_period = int(s.get("rsi_period", 14))
        self.atr_period = int(s.get("atr_period", 14))
        self.atr_stop_mult = float(s.get("atr_stop_mult", 2.0))
        self.tp_rr = float(s.get("take_profit_rr", 2.0))

    def evaluate(self, candles) -> Optional[Signal]:
        if len(candles) < self.ema_slow + 2:
            return None
        closes = [c.close for c in candles]
        ema_f = Indicators.ema(closes, self.ema_fast)
        ema_s = Indicators.ema(closes, self.ema_slow)
        rsi = Indicators.rsi(closes, self.rsi_period)
        atr = Indicators.atr(candles, self.atr_period)
        price = closes[-1]
        if atr <= 0:
            return None
        stop_dist = self.atr_stop_mult * atr
        if ema_f > ema_s and rsi > 50.0:
            return Signal("LONG", price, price - stop_dist,
                          price + stop_dist * self.tp_rr, f"ema_f>{ema_s:.0f} rsi={rsi:.0f}")
        if ema_f < ema_s and rsi < 50.0:
            return Signal("SHORT", price, price + stop_dist,
                          price - stop_dist * self.tp_rr, f"ema_f<{ema_s:.0f} rsi={rsi:.0f}")
        return None


class MeanReversionStrategy:
    """RSI-extreme mean reversion with a TREND-REGIME GATE.

    Core: fade overbought/oversold extremes back toward the mean.
    GATE (the important part): mean reversion loses badly when it fades a
    strong trend (buying the dip in a crashing market = falling knife). So
    before taking any fade, check the regime with the EMA50 slope + price
    vs EMA. In a strong one-directional regime we refuse to fight the trend.
    """

    def __init__(self, cfg: dict):
        s = cfg.get("strategy", {})
        self.rsi_period = int(s.get("rsi_period", 14))
        self.rsi_os = float(s.get("rsi_oversold", 25))
        self.rsi_ob = float(s.get("rsi_overbought", 75))
        self.atr_period = int(s.get("atr_period", 14))
        self.atr_stop_mult = float(s.get("atr_stop_mult", 2.0))
        self.tp_rr = float(s.get("take_profit_rr", 1.5))
        # regime gate params (config-tunable, safe defaults)
        self.ema_period = int(s.get("regime_ema", 50))
        # min |slope| in ATR-units to call it a "strong trend"; below = choppy/ranging
        self.regime_min = float(s.get("regime_min_atr", 0.35))

    def _regime(self, candles):
        """Return ('up'|'down'|'flat', strength). Slope = (EMA_now-EMA_{k ago})/k
        normalized by ATR. Strong up/down = trend; low = ranging (fade-able)."""
        if len(candles) < self.ema_period + 3:
            return "flat", 0.0
        ema_s = Indicators.series([c.close for c in candles], self.ema_period)
        if len(ema_s) < 5:
            return "flat", 0.0
        now, back = ema_s[-1], ema_s[-6]  # 5-bar lookback
        atr = Indicators.atr(candles, self.atr_period) or 1e-9
        slope = (now - back) / 5.0 / atr  # EMA slope in ATR units/bar
        if slope > self.regime_min:
            return "up", slope
        if slope < -self.regime_min:
            return "down", -slope
        return "flat", 0.0

    def evaluate(self, candles) -> Optional[Signal]:
        if len(candles) < self.rsi_period + 2:
            return None
        closes = [c.close for c in candles]
        rsi = Indicators.rsi(closes, self.rsi_period)
        atr = Indicators.atr(candles, self.atr_period)
        price = closes[-1]
        if atr <= 0:
            return None
        stop_dist = self.atr_stop_mult * atr
        reg, strength = self._regime(candles)
        # RSI extreme under a strong OPPOSITE trend -> do NOT fade (falling knife)
        if rsi <= self.rsi_os and reg == "down":
            return None  # oversold but the trend is DOWN: buying that is a knife
        if rsi >= self.rsi_ob and reg == "up":
            return None  # overbought but trend is UP: shorting it is a knife
        if rsi <= self.rsi_os:
            return Signal("LONG", price, price - stop_dist,
                          price + stop_dist * self.tp_rr,
                          f"rsi={rsi:.0f} oversold reg={reg}({strength:.2f})")
        if rsi >= self.rsi_ob:
            return Signal("SHORT", price, price + stop_dist,
                          price - stop_dist * self.tp_rr,
                          f"rsi={rsi:.0f} overbought reg={reg}({strength:.2f})")
        return None
