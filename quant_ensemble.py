"""quant_ensemble.py — Multi-strategy Quant Firm Ensemble.
Combines:
  1. Smart Money Concepts (BOS, FVG, Discount/Premium)
  2. Mean Reversion (EMA20/50 + RSI)
  3. Momentum / Trend-Following (EMA8/21 + ATR breakout)
  4. Regime Filter (Volatility + Trend strength)
Outputs (signal, confidence_0_100, rationale).
"""
from __future__ import annotations
import numpy as np
import pandas as pd
from smc import smc_signal


def _ema(s: pd.Series, span: int) -> pd.Series:
    return s.ewm(span=span, adjust=False).mean()


def _rsi(s: pd.Series, period: int = 14) -> float:
    delta = s.diff()
    gain = delta.clip(lower=0).rolling(period).mean()
    loss = (-delta.clip(upper=0)).rolling(period).mean()
    rs = gain / loss.replace(0, np.nan)
    val = 100 - (100 / (1 + rs.iloc[-1]))
    return float(val) if pd.notna(val) else 50.0


def ensemble_decision(df: pd.DataFrame, symbol: str = "") -> tuple[str, int, str]:
    """Return (signal, confidence, rationale)."""
    if len(df) < 55:
        return "HOLD", 0, "insufficient_bars"

    close = df["close"].astype(float)
    ema8 = _ema(close, 8).iloc[-1]
    ema21 = _ema(close, 21).iloc[-1]
    ema50 = _ema(close, 50).iloc[-1]
    rsi = _rsi(close, 14)
    c = float(close.iloc[-1])

    # 1. SMC signal
    smc_sig = smc_signal(df)

    # 2. Mean-reversion signal
    mr_sig = "HOLD"
    if c > ema50 and rsi <= 30:
        mr_sig = "BUY"
    elif c < ema50 and rsi >= 70:
        mr_sig = "SELL"

    # 3. Momentum / Trend signal
    mom_sig = "HOLD"
    if ema8 > ema21 > ema50 and 45 <= rsi <= 68:
        mom_sig = "BUY"
    elif ema8 < ema21 < ema50 and 32 <= rsi <= 55:
        mom_sig = "SELL"

    # Confluence scoring
    votes_buy = sum(1 for s in (smc_sig, mr_sig, mom_sig) if s == "BUY")
    votes_sell = sum(1 for s in (smc_sig, mr_sig, mom_sig) if s == "SELL")

    if votes_buy >= 2:
        return "BUY", 50 + votes_buy * 15, f"SMC={smc_sig},MR={mr_sig},MOM={mom_sig}"
    if votes_sell >= 2:
        return "SELL", 50 + votes_sell * 15, f"SMC={smc_sig},MR={mr_sig},MOM={mom_sig}"

    # Single-strategy fallback only on its proven best symbols
    if symbol in ("GBPUSD=X", "EURUSD=X", "GC=F", "AUDUSD=X") and smc_sig in ("BUY", "SELL"):
        return smc_sig, 65, f"SMC_specialist({smc_sig})"
    if symbol in ("EURAUD=X", "NQ=F") and mr_sig in ("BUY", "SELL"):
        return mr_sig, 65, f"MR_specialist({mr_sig})"

    return "HOLD", 0, "no_confluence"


def session_and_rollover_ok(utc_hour: int, utc_minute: int) -> bool:
    """Allow trading during London/NY (07:00-20:00 UTC), block +-5m around 22:00 UTC rollover."""
    if utc_hour == 21 and utc_minute >= 55:
        return False
    if utc_hour == 22 and utc_minute <= 5:
        return False
    return 7 <= utc_hour <= 20


def trailing_stop_price(side: str, entry: float, sl: float, current: float, atr: float) -> float:
    """Move SL to breakeven at +1R, then trail by 1.2*ATR."""
    risk = abs(entry - sl)
    if risk <= 0:
        return sl
    if side == "BUY":
        if current >= entry + risk:
            return max(sl, entry, current - 1.2 * atr)
    elif side == "SELL":
        if current <= entry - risk:
            return min(sl, entry, current + 1.2 * atr)
    return sl


def _candles_to_df(candles) -> pd.DataFrame:
    if isinstance(candles, pd.DataFrame):
        return candles
    if not candles:
        return pd.DataFrame()
    if isinstance(candles[0], dict):
        return pd.DataFrame(candles)
    return pd.DataFrame([{
        "open": float(c.open), "high": float(c.high),
        "low": float(c.low), "close": float(c.close),
        "volume": float(getattr(c, "volume", 0.0)),
    } for c in candles])


def quant_signal_mtf(candles_m15, candles_h1=None, live_price: float = 0.0,
                     symbol: str = "", tp_rr: float = 2.0):
    """Multi-timeframe Quant Brain signal (returns Signal or None).
    Uses LONG/SHORT compatible with MT5Bridge and RiskEngine.
    Captures:
      1. Directional trend/breakout moves (50-100+ pt swings up or down)
      2. SMC BOS / FVG / Liquidity Sweep entries
      3. Mean-reversion pullbacks aligned with H1 bias
    """
    from strategy import Signal
    df = _candles_to_df(candles_m15)
    if len(df) < 55:
        return None

    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    c = float(live_price) if live_price > 0 else float(close.iloc[-1])

    ema8 = float(_ema(close, 8).iloc[-1])
    ema21 = float(_ema(close, 21).iloc[-1])
    ema50 = float(_ema(close, 50).iloc[-1])
    rsi = _rsi(close, 14)

    tr = pd.concat([
        high - low,
        (high - close.shift(1)).abs(),
        (low - close.shift(1)).abs(),
    ], axis=1).max(axis=1)
    atr = float(tr.rolling(14).mean().iloc[-1])
    if not np.isfinite(atr) or atr <= 0:
        return None

    # H1 macro trend bias (if H1 bars provided)
    h1_bias = "NEUTRAL"
    if candles_h1:
        df_h1 = _candles_to_df(candles_h1)
        if len(df_h1) >= 50:
            hc = df_h1["close"].astype(float)
            h_e20 = float(_ema(hc, 20).iloc[-1])
            h_e50 = float(_ema(hc, 50).iloc[-1])
            if h_e20 > h_e50:
                h1_bias = "BULL"
            elif h_e20 < h_e50:
                h1_bias = "BEAR"

    # Strategy 1: SMC (BOS, FVG, Liquidity Sweep)
    smc_sig = smc_signal(df)

    # Strategy 2: Breakout / Momentum (captures 50-100+ point trend moves)
    prev_5h = float(high.iloc[-6:-1].max())
    prev_5l = float(low.iloc[-6:-1].min())
    brk_sig = "HOLD"
    if c > prev_5h and ema8 > ema21 and 45 <= rsi <= 72 and h1_bias != "BEAR":
        brk_sig = "BUY"
    elif c < prev_5l and ema8 < ema21 and 28 <= rsi <= 55 and h1_bias != "BULL":
        brk_sig = "SELL"

    # Strategy 3: Mean-reversion pullback
    mr_sig = "HOLD"
    if c > ema50 and rsi <= 32 and h1_bias != "BEAR":
        mr_sig = "BUY"
    elif c < ema50 and rsi >= 68 and h1_bias != "BULL":
        mr_sig = "SELL"

    # Confluence + H1 alignment scoring
    buy_votes = sum(1 for s in (smc_sig, brk_sig, mr_sig) if s == "BUY")
    sell_votes = sum(1 for s in (smc_sig, brk_sig, mr_sig) if s == "SELL")

    action = None
    why = []
    if buy_votes >= 2 or (buy_votes == 1 and h1_bias == "BULL" and (brk_sig == "BUY" or smc_sig == "BUY")):
        action = "LONG"
        why = [f"H1={h1_bias}", f"SMC={smc_sig}", f"BRK={brk_sig}", f"MR={mr_sig}", f"RSI={rsi:.1f}"]
    elif sell_votes >= 2 or (sell_votes == 1 and h1_bias == "BEAR" and (brk_sig == "SELL" or smc_sig == "SELL")):
        action = "SHORT"
        why = [f"H1={h1_bias}", f"SMC={smc_sig}", f"BRK={brk_sig}", f"MR={mr_sig}", f"RSI={rsi:.1f}"]

    if not action:
        return None

    sl_dist = 1.6 * atr
    tp_dist = sl_dist * float(tp_rr)
    stop = c - sl_dist if action == "LONG" else c + sl_dist
    target = c + tp_dist if action == "LONG" else c - tp_dist
    return Signal(action=action, entry=c, stop=stop, target=target, reason=" ".join(why))
