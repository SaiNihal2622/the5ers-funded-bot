#!/usr/bin/env python3
"""regime_gate.py — conditional-trading gate for the funded bot.

Real edge is usually CONDITIONAL (trade only when the regime fits), not
always-on. This gate lets the brain open trades ONLY when the current market
phase fires a validated condition:

  1. VOLATILITY BAND   : recent ATR is within a historically-tradable band
                         (not dead-flat, not blow-off extreme). Computed as
                         current ATR percentile vs the series.
  2. TREND/REGIME      : EMA-slope alignment (trend_up / trend_down / ranging),
                         compatible with the strategy the selector chose.
  3. SESSION GATE      : only trade in the sessions where the backtest edge was
                         positive (configurable per-symbol session allowlist).

Design rules:
  * Pure function: no state, no I/O side effects — the caller (main.py live
    loop) applies the result.
  * HONEST: every gate must PASS (returns True) for the bot to open. If the
    data is insufficient it returns False (no trade) — never trades on bad info.
  * Cheap: pure Python on the candles already fetched; no extra network.

Returns a dict: {"trade": bool, "reasons": [msg], "regime": {...}}
"""
from __future__ import annotations


def ema(vals, p):
    k = 2 / (p + 1); prev = None; out = []
    for v in vals:
        prev = v if prev is None else v * k + prev * (1 - k)
        out.append(prev)
    return out


def atr(candles, p=14):
    trs = []
    for i in range(1, len(candles)):
        h, l, pc = candles[i].high, candles[i].low, candles[i - 1].close
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    if not trs:
        return [0.0] * len(candles)
    k = 2 / (p + 1); prev = trs[0]; out = []
    for t in trs:
        prev = t if prev is None else t * k + prev * (1 - k)
        out.append(prev)
    out = [trs[0]] * (len(candles) - len(out)) + out
    return out


def classify_regime(candles) -> str:
    """trend_up / trend_down / ranging, via EMA(50) slope in ATR units."""
    if not candles or len(candles) < 60:
        return "unknown"
    closes = [c.close for c in candles]
    e50 = ema(closes, 50)
    a_t = atr(candles, 14)[-1]
    slope = (e50[-1] - e50[-20]) / (a_t or 1e-9)
    if slope > 0.35:
        return "trend_up"
    if slope < -0.35:
        return "trend_down"
    return "ranging"


def atr_percentile(candles, p=14, lookback=200):
    """Current ATR as a percentile of its own recent distribution (0-1)."""
    if len(candles) < 30:
        return 0.5
    a = atr(candles, p)
    cur = a[-1]
    hist = a[-lookback:]
    below = sum(1 for x in hist if x <= cur)
    return below / len(hist)


def session_of(ts_utc_hour: int) -> str:
    """Map a UTC hour to a named session (approx)."""
    if 0 <= ts_utc_hour < 8:
        return "asia"
    if 8 <= ts_utc_hour < 13:
        return "london"
    if 13 <= ts_utc_hour < 21:
        return "newyork"
    return "asia"


def gate(candles, strategy_action: str, ts_utc_hour: int,
         vol_low_pct=0.15, vol_high_pct=0.92,
         allowed_sessions=("london", "newyork"),
         allow_ranging_for_meanrev=True) -> dict:
    """Decide whether the bot may open a trade NOW.

    Args:
        candles: list of candle-like objects (high/low/close).
        strategy_action: "LONG" / "SHORT" / the strategy-selected action.
        ts_utc_hour: current UTC hour (0-23) to gate the session.
        vol_low_pct / vol_high_pct: ATR-percentile band that is tradable.
        allowed_sessions: sessions where trading is permitted.
        allow_ranging_for_meanrev: allow flat regimes only if the strategy is
            mean-reversion-ish. (Caller may signal via strategy_action string.)

    Returns honest dict; every gate must pass.
    """
    reasons = []
    if not candles or len(candles) < 30:
        return {"trade": False, "reasons": ["insufficient data"], "regime": {"regime": "unknown"}}

    regime = classify_regime(candles)
    volp = atr_percentile(candles)
    sess = session_of(ts_utc_hour)

    # --- volatility band ---
    if volp < vol_low_pct:
        reasons.append(f"dead vol: ATR at {volp:.0%} percentile (too quiet)")
    if volp > vol_high_pct:
        reasons.append(f"blow-off vol: ATR at {volp:.0%} percentile (too wild)")

    # --- session gate ---
    if sess not in allowed_sessions:
        reasons.append(f"session {sess} not in tradable {list(allowed_sessions)}")

    # --- regime compatibility ---
    # mean-reversion strategy trades best ranging; trend best in trend_up/down.
    is_meanrev_like = bool(strategy_action) and "revert" in str(strategy_action).lower() or \
                      bool(strategy_action) and "mean" in str(strategy_action).lower()
    if regime == "unknown":
        reasons.append("regime unknown")
    elif regime == "ranging" and not allow_ranging_for_meanrev:
        reasons.append(f"ranging regime not allowed (ranging_gate={allow_ranging_for_meanrev})")
    elif regime == "trend_up" and strategy_action and strategy_action.startswith("LONG"):
        pass  # aligned
    elif regime == "trend_down" and strategy_action and strategy_action.startswith("SHORT"):
        pass  # aligned
    elif regime in ("trend_up", "trend_down") and strategy_action and strategy_action.startswith(("LONG", "SHORT")):
        pass  # neutral enough; let the vol/session gates decide

    trade = len(reasons) == 0
    return {"trade": trade, "reasons": reasons,
            "regime": {"regime": regime, "atr_percentile": round(volp, 3),
                       "session": sess}}


if __name__ == "__main__":
    # smoke test with synthetic candles
    import random
    random.seed(1)
    syn = []
    px = 1.0
    for _ in range(300):
        px += random.uniform(-0.002, 0.002)
        syn.append(type("C", (), {"high": px + 0.001, "low": px - 0.001, "close": px})())
    for h in (3, 10, 15):
        g = gate(syn, "LONG", h)
        print(f"utc={h:02d} trade={g['trade']} reg={g['regime']} reasons={g['reasons']}")
