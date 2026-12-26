#!/usr/bin/env bash
# Run the strategy scan across all symbols+timeframes, bounded, incremental.
# Uses scan_one.py which has a hard 8s per-fetch timeout — no hangs.
set -u
cd /root/jarvis-bots/the5ers-funded-bot
PY=.venv/bin/python
SYMBOLS="AUDUSD=X EURAUD=X GBPAUD=X GBPUSD=X EURUSD=X GC=F NQ=F USDJPY=X USDCAD=X"
TFS="15m 30m 1h 4h"
BARS=2500
for sym in $SYMBOLS; do
  for tf in $TFS; do
    echo "=== scan $sym $tf ==="
    timeout 90 $PY scan_one.py "$sym" "$tf" $BARS 2>&1 | tail -12
  done
done
echo "SCAN_COMPLETE"
