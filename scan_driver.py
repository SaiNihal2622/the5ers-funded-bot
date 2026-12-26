#!/usr/bin/env python3
"""Driver: run scan_one across all symbols+timeframes, skipping existing files.
Writes each result incrementally; never hangs (scan_one has 8s fetch timeout).
"""
import subprocess, sys, time
from pathlib import Path

ROOT = Path("/root/jarvis-bots/the5ers-funded-bot")
PY = str(ROOT / ".venv" / "bin" / "python")
SYMS = ["AUDUSD=X", "EURAUD=X", "GBPAUD=X", "GBPUSD=X", "EURUSD=X",
        "GC=F", "NQ=F", "USDJPY=X", "USDCAD=X"]
TFS = ["15m", "30m", "1h", "4h"]

def fn(sym, tf):
    safe = sym.replace("/", "_").replace("=", "_")
    return ROOT / "data_cache" / f"scan_{tf}_{safe}.json"

for sym in SYMS:
    for tf in TFS:
        out = fn(sym, tf)
        if out.exists():
            print(f"skip {sym} {tf} (exists)", flush=True)
            continue
        print(f"scan {sym} {tf} (bars=2500)...", flush=True)
        try:
            r = subprocess.run([PY, "scan_one.py", sym, tf, "2500"], cwd=ROOT,
                               capture_output=True, text=True, timeout=90)
            if r.returncode != 0:
                print(f"  -> err: {(r.stderr or r.stdout)[-150:]}", flush=True)
            else:
                last = [l for l in r.stdout.splitlines() if l.strip()][-1:] 
                if last:
                    print(f"  {last[0][:90]}", flush=True)
        except subprocess.TimeoutExpired:
            print(f"  -> timeout {sym} {tf}", flush=True)
print("SCAN_ALL_DONE", flush=True)
