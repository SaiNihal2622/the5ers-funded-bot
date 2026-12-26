#!/usr/bin/env python3
"""Parse openclaw plugins list output and print a clean name/status table."""
import subprocess, sys, re

def run(args):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=60)
        return r.stdout
    except Exception as e:
        return f"ERR {e}"

# Try JSON first
out = run(["openclaw", "plugins", "list", "--json"])
parsed = None
if out and not out.startswith("ERR") and out.strip():
    try:
        import json
        d = json.loads(out)
        # could be list or {"plugins": [...]}
        items = d if isinstance(d, list) else d.get("plugins", d.get("data", []))
        parsed = []
        for it in items:
            if isinstance(it, dict):
                parsed.append((it.get("name","?"), it.get("status","?")))
    except Exception:
        parsed = None

if parsed:
    print(f"{'NAME':<40} STATUS")
    for n, s in sorted(parsed):
        print(f"{n:<40} {s}")
else:
    # fallback: textual
    print("=== textual fallback ===")
    print(out[:3000])
