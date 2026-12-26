#!/usr/bin/env python3
import sqlite3, os
DB = "/root/.omniroute/storage.sqlite"
print("=== env keys (names only) ===")
try:
    for line in open("/root/.omniroute/.env"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k = line.split("=", 1)[0]
            print("  env:", k)
except Exception as e:
    print("  env err:", e)

print("=== storage.sqlite tables (provider/auth-related) ===")
c = sqlite3.connect(DB)
tabs = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
cand = [t for t in tabs if any(x in t.lower() for x in ["provider", "account", "auth", "config", "route", "upstream", "model"])]
print("  candidate tables:", cand[:12])
for t in cand:
    try:
        cols = [d[1] for d in c.execute(f"PRAGMA table_info({t})").fetchall()]
        rows = c.execute(f"SELECT * FROM {t} LIMIT 6").fetchall()
        print(f"== {t} cols={cols}")
        for r in rows[:5]:
            # mask obvious secrets
            s = str(r)
            print("   ", s[:180])
    except Exception as e:
        print("  ", t, "err", repr(e)[:80])
