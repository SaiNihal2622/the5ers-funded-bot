"""kronos_cortex.py — Kronos financial foundation model as a per-symbol
forecast daemon. Runs in the dedicated kronos venv so it never pollutes the
fundbrain env. Loads Kronos-mini (4.1M, ~1.5s/forecast CPU), forecasts the
next N bars for every traded symbol, and writes data_cache/kronos_signal.json
with E[r], sigma (dispersion-as-confidence), direction, and horizon.

The brain reads kronos_signal.json exactly like market_brief.json — it is an
ENHANCEMENT / third opinion, never a single point of failure. Absent or stale
=> the deterministic + LLM verdict stands alone.
"""
from __future__ import annotations
import json, sys, time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import numpy as np

ROOT = Path("/root/jarvis-bots/fundbrain")
MODEL_DIR = Path("/root/jarvis-bots/kronos")
if str(MODEL_DIR) not in sys.path:
    sys.path.insert(0, str(MODEL_DIR))

# traded symbols + their candle fetch via the bot's data module (reuse it)
SYMBOLS = ["AUDUSD=X", "EURUSD=X", "GBPUSD=X", "EURUSD=X", "GC=F", "NQ=F"]
TIMEFRAME = "4h"
HORIZON = 12          # forecast bars ahead
SAMPLES = 20          # Monte-Carlo paths
CONTEXT = 512
STALE_HOURS = 6.0

_predictor = None

def _load():
    global _predictor
    if _predictor is not None:
        return _predictor
    from model import Kronos, KronosTokenizer, KronosPredictor
    tokenizer = KronosTokenizer.from_pretrained("NeoQuasar/Kronos-Tokenizer-base")
    model = Kronos.from_pretrained("NeoQuasar/Kronos-mini")
    _predictor = KronosPredictor(model, tokenizer, device="cpu", max_context=CONTEXT)
    return _predictor

def fetch_candles(symbol: str, limit: int = 600):
    """Reuse the bot's candle fetcher for consistency with what it trades."""
    sys.path.insert(0, str(ROOT))
    from data import fetch_klines
    bars = fetch_klines(symbol, interval=TIMEFRAME, limit=limit)
    if not bars:
        return None
    recs = []
    for b in bars:
        recs.append({
            "open": b.open, "high": b.high, "low": b.low,
            "close": b.close, "volume": getattr(b, "volume", 0),
            "_t": pd.to_datetime(b.ts, unit="s", utc=True),
        })
    df = pd.DataFrame(recs).set_index("_t")
    if "amount" not in df.columns:
        df["amount"] = df["close"] * df["volume"]
    df = df[["open", "high", "low", "close", "volume", "amount"]].dropna()
    return df

def forecast(df: pd.DataFrame, pred: object):
    ctx = df.iloc[-CONTEXT:]
    step = ctx.index[-1] - ctx.index[-2]
    x_df = ctx[["open", "high", "low", "close", "volume", "amount"]]
    x_ts = ctx.index.to_series().reset_index(drop=True)
    y_ts = pd.Series(pd.date_range(ctx.index[-1] + step, periods=HORIZON, freq=step))
    last = float(ctx["close"].iloc[-1])
    # Monte-Carlo paths
    paths = []
    out = pred.predict(df=x_df, x_timestamp=x_ts, y_timestamp=y_ts,
                       pred_len=HORIZON, T=1.0, top_p=0.9, sample_count=SAMPLES)
    if isinstance(out, list):
        paths = out
    else:
        paths = [out]
        for _ in range(SAMPLES - 1):
            paths.append(pred.predict(df=x_df, x_timestamp=x_ts, y_timestamp=y_ts,
                                      pred_len=HORIZON, T=1.0, top_p=0.9, sample_count=1))
    closes = np.vstack([p["close"].to_numpy(dtype=float) for p in paths])
    term_ret = np.log(closes[:, -1] / last)
    e_r = float(np.mean(term_ret))
    sigma = float(np.std(term_ret, ddof=1)) if len(term_ret) > 1 else 0.0
    return {
        "expected_return_pct": round(e_r * 100, 4),
        "sigma_pct": round(max(sigma, 1e-6) * 100, 4),
        "dir_ratio": round(e_r / max(sigma, 1e-9), 3),
        "direction": "+1" if e_r > 1e-5 else ("-1" if e_r < -1e-5 else "0"),
        "last_close": round(last, 4),
        "horizon": HORIZON,
        "n_paths": len(paths),
    }

def main():
    pred = _load()
    out = {"freshness": "", "timeframe": TIMEFRAME, "symbols": {}}
    for sym in sorted(set(SYMBOLS)):
        try:
            t0 = time.time()
            df = fetch_candles(sym)
            if df is None or len(df) < 60:
                out["symbols"][sym] = {"error": "no data"}
                continue
            res = forecast(df, pred)
            res["compute_ms"] = int((time.time() - t0) * 1000)
            out["symbols"][sym] = res
            print(f"[kronos] {sym}: dir={res['direction']} E[r]={res['expected_return_pct']:+.3f}% "
                  f"sigma={res['sigma_pct']:.2f}% ratio={res['dir_ratio']}")
        except Exception as e:
            print(f"[kronos] {sym} ERROR: {e}")
            out["symbols"][sym] = {"error": str(e)}
    out["freshness"] = datetime.now(timezone.utc).isoformat()
    out_path = ROOT / "data_cache" / "kronos_signal.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"[kronos] wrote {out_path}")

if __name__ == "__main__":
    main()
