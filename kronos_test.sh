#!/usr/bin/env bash
# Finish Kronos setup: deps + checkpoint + first CPU forecast test.
set -u
cd /root/jarvis-bots/kronos-env
. .venv/bin/activate

echo "=== 1. install missing deps ==="
pip install --no-cache-dir --timeout=120 --retries=10 --index-url https://pypi.tuna.tsinghua.edu.cn/simple einops 2>&1 | tail -1

echo "=== 2. verify imports ==="
cd kronos-model && python -c "from model import Kronos, KronosTokenizer, KronosPredictor; print('kronos imports OK')" 2>&1 | tail -2

echo "=== 3. smoke-test: load Kronos-small checkpoint + forecast on synthetic candles ==="
python - <<'PYEOF'
import numpy as np, pandas as pd, time
from model import Kronos, KronosTokenizer, KronosPredictor
import torch
t0=time.time()
print("loading tokenizer NeoQuasar/Kronos-Tokenizer-base ...")
tok = KronosTokenizer.from_pretrained("NeoQuasar/Kronos-Tokenizer-base")
print("loading model NeoQuasar/Kronos-small ...")
model = Kronos.from_pretrained("NeoQuasar/Kronos-small")
pred = KronosPredictor(model, tok, device="cpu", max_context=512)
print(f"loaded in {time.time()-t0:.1f}s")
# synthetic candles matching bibi schema
n=300
idx=pd.date_range("2026-01-01", periods=n, freq="4h")
close=100+np.cumsum(np.random.randn(n)*0.5)
df=pd.DataFrame({
  "open":close-0.1,"high":close+0.8,"low":close-0.8,"close":close,
  "volume":np.abs(np.random.randn(n))*1000,
  "amount":np.abs(np.random.randn(n))*1e5,
}, index=idx)
x=df.loc[:,["open","high","low","close","volume","amount"]]
x_ts=df.index.to_series().reset_index(drop=True)
y_ts=pd.Series(pd.date_range(df.index[-1]+pd.Timedelta(hours=4), periods=24, freq="4h"))
print("forecasting 24 bars ahead, 3 sample paths on CPU...")
t1=time.time()
out=pred.predict(df=x, x_timestamp=x_ts, y_timestamp=y_ts, pred_len=24, T=1.0, top_p=0.9, sample_count=3)
f=out[0] if isinstance(out,list) else out
print(f"pred bars: {len(f)} rows | cols={list(f.columns)} | last close={float(f['close'].iloc[-1]):.2f}")
print(f"smoke forecast OK in {time.time()-t1:.1f}s (3 paths)")
PYEOF
