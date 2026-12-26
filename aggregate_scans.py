#!/usr/bin/env python3
"""Aggregate per-symbol scan files into one ranked ALL-market report."""
import json, glob, time
from pathlib import Path

ROOT = Path("/root/jarvis-bots/the5ers-funded-bot")
files = sorted(glob.glob(str(ROOT / "data_cache" / "scan_*.json")))
agg = {"ts": time.time(), "series": []}
for f in files:
    try:
        d = json.load(open(f))
        sym = d.get("symbol"); tf = d.get("interval")
        for key, v in d.get("results", {}).items():
            if v["n"] >= 10:
                agg["series"].append({"sym": sym, "tf": tf, "strat": key,
                                      "net": v["net"], "pf": v["pf"],
                                      "n": v["n"], "dd": v["dd"]})
    except Exception as e:
        print(f"skip {f}: {e}")
# rank: net-positive survivors with meaningful volume
pos = [s for s in agg["series"] if s["net"] > 0 and s["n"] >= 20]
pos.sort(key=lambda s: (s["net"] > 0, s["pf"]), reverse=True)
out = ROOT / "data_cache" / "strategy_population_aggregate.json"
out.write_text(json.dumps(agg, indent=2))
print(f"scanned files: {len(files)} | combos(n>=10): {len(agg['series'])} | NET-POSITIVE(n>=20): {len(pos)}")
print("=== TOP NET-POSITIVE (real) ===")
for s in pos[:25]:
    print(f"  {s['strat']:28} {s['sym']:9} {s['tf']:4} net=${s['net']:+.0f} pf={s['pf']:.2f} n={s['n']} dd={s['dd']:.0f}%")
print("=== TOP by PF (any, n>=10) ===")
top = sorted(agg["series"], key=lambda s: s["pf"], reverse=True)[:12]
for s in top:
    print(f"  {s['strat']:28} {s['sym']:9} {s['tf']:4} net=${s['net']:+.0f} pf={s['pf']:.2f} n={s['n']} dd={s['dd']:.0f}%")
