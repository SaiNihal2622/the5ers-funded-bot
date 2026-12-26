"""smc.py — Smart Money Concepts (SMC) engine for MT5/prop-firm trading.
Detects:
  - Swing Highs / Swing Lows
  - BOS (Break of Structure) & CHoCH (Change of Character)
  - Order Blocks (OB)
  - Fair Value Gaps (FVG)
  - Premium / Discount zones
"""
from __future__ import annotations
import numpy as np
import pandas as pd


def detect_swings(df: pd.DataFrame, lookback: int = 5) -> tuple[pd.Series, pd.Series]:
    """Return boolean Series (swing_high, swing_low)."""
    highs = df["high"]
    lows = df["low"]
    sh = (highs == highs.rolling(2 * lookback + 1, center=True).max())
    sl = (lows == lows.rolling(2 * lookback + 1, center=True).min())
    return sh.fillna(False), sl.fillna(False)


def detect_fvg(df: pd.DataFrame) -> tuple[bool, bool]:
    """Check if the last 3 bars form a bullish or bearish Fair Value Gap."""
    if len(df) < 3:
        return False, False
    c1_h, c1_l = float(df["high"].iloc[-3]), float(df["low"].iloc[-3])
    c3_h, c3_l = float(df["high"].iloc[-1]), float(df["low"].iloc[-1])
    bull_fvg = c3_l > c1_h
    bear_fvg = c3_h < c1_l
    return bull_fvg, bear_fvg


def detect_liquidity_sweep(df: pd.DataFrame, lookback: int = 15) -> tuple[bool, bool]:
    """Detect stop-hunt wick sweeps above recent highs (bearish) or below recent lows (bullish)."""
    if len(df) < lookback + 2:
        return False, False
    prev_high = float(df["high"].iloc[-lookback - 1:-1].max())
    prev_low = float(df["low"].iloc[-lookback - 1:-1].min())
    cur_h = float(df["high"].iloc[-1])
    cur_l = float(df["low"].iloc[-1])
    cur_c = float(df["close"].iloc[-1])
    bull_sweep = cur_l < prev_low and cur_c > prev_low
    bear_sweep = cur_h > prev_high and cur_c < prev_high
    return bull_sweep, bear_sweep


def smc_signal(df: pd.DataFrame, lookback: int = 5) -> str:
    """Return 'BUY', 'SELL', or 'HOLD' using SMC structure + FVG + Liquidity Sweep + Premium/Discount."""
    if len(df) < max(30, lookback * 4):
        return "HOLD"

    close = float(df["close"].iloc[-1])
    prev_close = float(df["close"].iloc[-2])

    # Recent range for Premium / Discount (50% equilibrium)
    recent_high = float(df["high"].iloc[-20:].max())
    recent_low = float(df["low"].iloc[-20:].min())
    eq = (recent_high + recent_low) / 2.0
    in_discount = close <= eq
    in_premium = close >= eq

    # Structure break (BOS) against recent swing
    sh, sl = detect_swings(df.iloc[:-1], lookback=lookback)
    last_sh = float(df.iloc[:-1].loc[sh, "high"].iloc[-1]) if sh.any() else recent_high
    last_sl = float(df.iloc[:-1].loc[sl, "low"].iloc[-1]) if sl.any() else recent_low

    bull_bos = prev_close <= last_sh < close
    bear_bos = prev_close >= last_sl > close

    bull_fvg, bear_fvg = detect_fvg(df)
    bull_sweep, bear_sweep = detect_liquidity_sweep(df)

    # Buy in discount on bullish BOS, FVG, or liquidity sweep
    if in_discount and (bull_bos or bull_fvg or bull_sweep):
        return "BUY"
    # Sell in premium on bearish BOS, FVG, or liquidity sweep
    if in_premium and (bear_bos or bear_fvg or bear_sweep):
        return "SELL"
    return "HOLD"
