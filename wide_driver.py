#!/usr/bin/env python3
"""Driver: run wide_scan across all symbols x timeframes, incremental."""
import subprocess, time
from pathlib import Path

ROOT = Path("/root/jarvis-bots/the5ers-funded-bot")
PY = str(ROOT / ".venv" / "bin" / "python")
SYMS = ["AUDUSD=X", "EURAUD=X", "GBPAUD=X", "GBPUSD=X", "EURUSD=X",
        "GC=F", "NQ=F", "USDJPY=X", "USDCAD=X", "XAUUSD", "BTC-USD", "ETH-USD"]
TFS = ["15m", "30m", "1h", "4h"]

for sym in SYMS:
    for tf in TFS:
        safe = sym.replace("/", "_").replace("=", "_")
        out = ROOT / "data_cache" / f"wide_{tf}_{safe}.json"
        if out.exists():
            print(f"skip {sym} {tf} (exists)", flush=True)
            continue
        print(f"WIDE scan {sym} {tf}...", flush=True)
        try:
            r = subprocess.run([PY, "wide_scan.py", sym, tf, "2500"],
                               cwd=ROOT, capture_output=True, text=True, timeout=600)
            if r.returncode != 0:
                print(f"  -> err {(r.stderr or r.stdout)[-150:]}", flush=True)
        except subprocess.TimeoutExpired:
            print(f"  -> timeout {sym} {tf}", flush=True)
print("WIDE_SCAN_ALL_DONE", flush=True)
