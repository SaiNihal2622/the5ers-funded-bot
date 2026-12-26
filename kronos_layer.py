"""kronos_layer.py — Kronos financial foundation model as a brain signal.

Kronos (Tsinghua, MIT, AAAI 2026) is a foundation model trained on 12B
candles across 45 exchanges. It forecasts price direction + volatility
zero-shot on any asset. This layer adds Kronos as a THIRD opinion in the
brain: it confirms or vetoes the strategy's signal based on the model's
forecasted direction.

Design:
- Loads Kronos-mini (4.1M params) once, runs on CPU (~1.5s per forecast).
- For a LONG signal: Kronos must forecast UP (or at least not strongly DOWN).
- For a SHORT signal: Kronos must forecast DOWN (or not strongly UP).
- Returns a confidence multiplier + veto flag.
- On any error/timeout, returns neutral (1.0, no veto) — the deterministic
  brain + LLM still stand. Kronos is an enhancement, never a single point
  of failure.
"""
from __future__ import annotations
import os
import sys
import threading
from pathlib import Path

# Kronos repo path
KRONOS_DIR = Path(__file__).resolve().parent.parent / "kronos"
if str(KRONOS_DIR) not in sys.path:
    sys.path.insert(0, str(KRONOS_DIR))

_lock = threading.Lock()
_predictor = None
_loaded = False


def _get_predictor():
    """Lazy-load Kronos-mini once (thread-safe). Returns None on failure."""
    global _predictor, _loaded
    if _loaded:
        return _predictor
    with _lock:
        if _loaded:
            return _predictor
        try:
            import pandas as pd  # noqa
            from model import Kronos, KronosTokenizer, KronosPredictor
            tokenizer = KronosTokenizer.from_pretrained("NeoQuasar/Kronos-Tokenizer-2k")
            model = Kronos.from_pretrained("NeoQuasar/Kronos-mini")
            _predictor = KronosPredictor(model, tokenizer, max_context=2048)
            _loaded = True
            print("[kronos] Kronos-mini loaded (CPU)")
        except Exception as e:
            print(f"[kronos] load failed: {e}")
            _loaded = True  # don't retry every signal
            _predictor = None
        return _predictor


def forecast_direction(candles, horizon: int = 6) -> float | None:
    """Forecast the next `horizon` periods. Returns expected % change or None."""
    pred = _get_predictor()
    if pred is None:
        return None
    try:
        import pandas as pd
        df = pd.DataFrame({
            "open": [c.open for c in candles],
            "high": [c.high for c in candles],
            "low": [c.low for c in candles],
            "close": [c.close for c in candles],
            "volume": [1.0] * len(candles),
        })
        n = len(df)
        x_ts = pd.Series(pd.to_datetime([c.ts for c in candles], unit="s"))
        y_ts = pd.Series(pd.date_range(x_ts.iloc[-1], periods=horizon + 1, freq="h")[1:])
        pred_df = pred.predict(df=df, x_timestamp=x_ts, y_timestamp=y_ts,
                               pred_len=horizon, T=1.0, top_p=0.9, sample_count=1)
        last = df["close"].iloc[-1]
        fc = pred_df["close"].iloc[0]
        return (fc / last - 1.0) * 100.0
    except Exception as e:
        print(f"[kronos] forecast error: {e}")
        return None


def kronos_opinion(signal_action: str, candles, horizon: int = 6) -> dict:
    """Kronos third opinion on a signal. Returns {mult, veto, reason}."""
    pct = forecast_direction(candles, horizon)
    if pct is None:
        return {"mult": 1.0, "veto": False, "reason": "kronos unavailable"}
    # LONG wants UP, SHORT wants DOWN
    if signal_action == "LONG":
        if pct < -0.3:
            return {"mult": 0.5, "veto": True, "reason": f"kronos DOWN {pct:+.2f}% vs LONG"}
        if pct < 0:
            return {"mult": 0.7, "veto": False, "reason": f"kronos weak {pct:+.2f}%"}
        return {"mult": 1.1, "veto": False, "reason": f"kronos UP {pct:+.2f}% confirms"}
    else:  # SHORT
        if pct > 0.3:
            return {"mult": 0.5, "veto": True, "reason": f"kronos UP {pct:+.2f}% vs SHORT"}
        if pct > 0:
            return {"mult": 0.7, "veto": False, "reason": f"kronos weak {pct:+.2f}%"}
        return {"mult": 1.1, "veto": False, "reason": f"kronos DOWN {pct:+.2f}% confirms"}
