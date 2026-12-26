#!/usr/bin/env python3
"""Strategy Factory WIDE — the honest full-market edge search.

Runs a genuinely broad sweep against CURRENT live data: longer history,
multiple timeframes, per-symbol selection, more archetypes, and a parameter
grid. Output: ONLY net-positive, trade-rich survivors (real numbers).

Earns its name ONLY by being honest: if the market is not paying any of these
signal families right now, it returns ZERO survivors and says so plainly — it
does NOT invent an edge.
"""
from __future__ import annotations
import json, os, sys, itertools, time
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from data import fetch_klines, fetch_gold_klines

ROOT = Path("/root/jarvis-bots/the5ers-funded-bot")
OUT = ROOT / "data_cache" / "strategy_population_wide.json"

SYMBOLS = ["AUDUSD=X", "EURAUD=X", "GBPAUD=X", "GBPUSD=X", "EURUSD=X", "GC=F", "NQ=F",
           "USDJPY=X", "USDCAD=X", "XAUUSD", "BTC-USD", "ETH-USD"]
TIMEFRAMES = ["15m", "30m", "1h", "4h"]
WINDOWS = {"15m": 2000, "30m": 2000, "1h": 3000, "4h": 2000}

# --- indicators ---
def ema(vals, p):
    k = 2 / (p + 1); prev = None; out = []
    for v in vals:
        prev = v if prev is None else v * k + prev * (1 - k); out.append(prev)
    return out

def rsi(closes, p=14):
    out, g, l = [50.0], 0.0, 0.0
    for i in range(1, len(closes)):
        ch = closes[i] - closes[i-1]
        g = max(ch,0) + g*(p-1)/p; l = max(-ch,0) + l*(p-1)/p
        out.append(50.0 if l==0 else 100 - 100/(1 + g/l))
    return out

def atr(cs, p=14):
    trs = [max(cs[i].high-cs[i].low, abs(cs[i].high-cs[i-1].close), abs(cs[i].low-cs[i-1].close)) for i in range(1,len(cs))]
    if not trs: return [0.0]*len(cs)
    k = 2/(p+1); prev=trs[0]; out=[]
    for t in trs:
        prev = t if prev is None else t*k + prev*(1-k); out.append(prev)
    out = [trs[0]]*(len(cs)-len(out)) + out
    return out

@dataclass
class Cand:
    open: float; high: float; low: float; close: float; time: int

def as_cands(raw):
    out=[]
    for c in raw:
        try: out.append(Cand(open=float(c.open), high=float(c.high), low=float(c.low),
                             close=float(c.close), time=int(getattr(c,"time",0))))
        except: continue
    return out

# --- signal archetypes (parameterised) ---
def mk_ema_cross(fast, slow):
    def f(cs):
        ef, es = ema([c.close for c in cs], fast), ema([c.close for c in cs], slow)
        i=len(cs)-1
        if i<2: return None
        pf, ps, cf, cs_ = ef[i-1], es[i-1], ef[i], es[i]
        if pf<=ps and cf>cs_: return "LONG", cs[i].close
        if pf>=ps and cf<cs_: return "SHORT", cs[i].close
        return None
    return f

def mk_rsi_rev(lo, hi):
    def f(cs):
        r = rsi([c.close for c in cs]); i=len(cs)-1
        if i<2: return None
        if r[i-1]<lo and r[i]>=lo: return "LONG", cs[i].close
        if r[i-1]>hi and r[i]<=hi: return "SHORT", cs[i].close
        return None
    return f

def mk_donchian(n):
    def f(cs):
        i=len(cs)-1
        if i<n: return None
        win=cs[i-n:i]; hi=max(c.close for c in win); lo=min(c.low for c in win)
        if cs[i].close>hi: return "LONG", cs[i].close
        if cs[i].close<lo: return "SHORT", cs[i].close
        return None
    return f

def mk_boll_bb(sd):
    def f(cs):
        i=len(cs)-1
        if i<20: return None
        closes=[c.close for c in cs[i-20:i]]; mid=sum(closes)/len(closes)
        var=sum((x-mid)**2 for x in closes)/len(closes); st=var**0.5
        lo_band, hi_band = mid - sd*st, mid + sd*st
        cur=cs[i].close; prev=cs[i-1].close
        if prev<lo_band and cur>=lo_band: return "LONG", cur
        if prev>hi_band and cur<=hi_band: return "SHORT", cur
        return None
    return f

def mk_mean_z(period, z):
    def f(cs):
        i=len(cs)-1
        if i<period: return None
        closes=[c.close for c in cs[i-period:i]]; m=sum(closes)/len(closes)
        var=sum((x-m)**2 for x in closes)/len(closes); sd=var**0.5
        cur=cs[i].close
        if sd and (m-cur)/sd > z: return "SHORT", cur
        if sd and (cur-m)/sd > z: return "LONG", cur
        return None
    return f

FACTORY = {
    "ema_cross": lambda p: mk_ema_cross(p["fast"], p["slow"]),
    "rsi_rev":    lambda p: mk_rsi_rev(p["lo"], p["hi"]),
    "donchian":   lambda p: mk_donchian(p["n"]),
    "boll":       lambda p: mk_boll_bb(p["sd"]),
    "mean_z":     lambda p: mk_mean_z(p["period"], p["z"]),
}

def generate():
    pop=[]
    for fast,slow in itertools.product((8,12,20,26),(30,50,100,200)):
        if fast>=slow: continue
        pop.append({"name":f"ema_{fast}_{slow}","type":"ema_cross",
                    "params":{"fast":fast,"slow":slow}})
    for lo,hi in [(20,80),(25,75),(30,70),(10,90)]:
        pop.append({"name":f"rsi_{lo}_{hi}","type":"rsi_rev","params":{"lo":lo,"hi":hi}})
    for n in (10,20,40,55):
        pop.append({"name":f"donch_{n}","type":"donchian","params":{"n":n}})
    for sd in (1.5,2.0,2.5,3.0):
        pop.append({"name":f"boll_{sd}","type":"boll","params":{"sd":sd}})
    for period in (20,50,100):
        for z in (1.5,2.0,2.5):
            pop.append({"name":f"mz_{period}_{z}","type":"mean_z","params":{"period":period,"z":z}})
    # stop/tp width variants
    expanded=[]
    for c in pop:
        for stop_atr, tp_rr in ((1.5,2.0),(2.0,1.5),(2.0,2.0),(1.0,2.5),(3.0,1.5),(1.5,3.0)):
            e=dict(c); e["stop_atr"], e["tp_rr"] = stop_atr, tp_rr
            expanded.append(e)
    return expanded

def bt(sig_fn, candles, stop_atr=2.0, tp_rr=1.5, start=10000.0):
    atrs = atr(candles,14)
    eq, peak, max_dd = start, start, 0.0
    trades, open_ = [], None
    for i in range(30, len(candles)):
        if open_ is None:
            s = sig_fn(candles[:i+1])
            if s:
                act, entry = s
                a = atrs[i] or 0.0001
                stop = entry - a*stop_atr if act=="LONG" else entry + a*stop_atr
                target = entry + a*stop_atr*tp_rr if act=="LONG" else entry - a*stop_atr*tp_rr
                open_ = {"action":act,"entry":entry,"stop":stop,"target":target,
                         "qty": 1000/(a*stop_atr)}
        else:
            b=candles[i]
            loss = (open_["action"]=="LONG" and b.low<=open_["stop"]) or \
                   (open_["action"]=="SHORT" and b.high>=open_["stop"])
            win = (not loss) and ((open_["action"]=="LONG" and b.high>=open_["target"]) or \
                                  (open_["action"]=="SHORT" and b.low<=open_["target"]))
            if win:
                pnl=abs(open_["target"]-open_["entry"])*open_["qty"]
                trades.append({"won":True,"pnl":round(pnl,2)}); eq+=pnl
            elif loss:
                pnl=-abs(open_["stop"]-open_["entry"])*open_["qty"]
                trades.append({"won":False,"pnl":round(pnl,2)}); eq+=pnl
            open_=None
            peak=max(peak,eq); max_dd=max(max_dd,(peak-eq)/peak*100)
    n=len(trades)
    if n==0: return {"n":0,"pf":0.0,"net":0.0,"wr":0.0,"dd":0.0}
    gw=sum(t["pnl"] for t in trades if t["won"]); gl=abs(sum(t["pnl"] for t in trades if not t["won"]))
    pf = gw/gl if gl else (99.0 if gw>0 else 0.0)
    return {"n":n,"pf":round(pf,2),"net":round(eq-start,2),
            "wr":round(len([t for t in trades if t["won"]])/n,3),"dd":round(max_dd,2)}

def loadcv(sym, interval, bars, _cache=None):
    key = (sym, interval)
    if _cache is not None and key in _cache:
        return _cache[key]
    try:
        if sym.upper().endswith("=X") or sym.upper() in ("GC=F","NQ=F","XAUUSD","BTC-USD","ETH-USD"):
            raw = fetch_gold_klines(interval, bars, symbol=sym)
        else:
            raw = fetch_klines(sym, interval, bars)
        out = as_cands(raw) if raw else []
    except Exception:
        out = []
    if _cache is not None:
        _cache[key] = out
    return out

def main():
    pop = generate()
    print(f"[factory-WIDE] generated {len(pop)} candidates x {len(TIMEFRAMES)} tf x {len(SYMBOLS)} syms", flush=True)
    results=[]
    t0=time.time()
    _cache = {}
    for cand in pop:
        maker = FACTORY.get(cand["type"])
        if not maker: continue
        sig = maker(cand["params"])
        all_n=0; net=0.0; pfs=[]; dds=[]
        per={}
        for tf in TIMEFRAMES:
            for sym in SYMBOLS:
                cs = loadcv(sym, tf, WINDOWS[tf], _cache)
                if len(cs) < 200: continue
                r = bt(sig, cs, stop_atr=cand["stop_atr"], tp_rr=cand["tp_rr"])
                all_n += r["n"]; net += r["net"]
                if r["n"]: pfs.append(r["pf"]); dds.append(r["dd"])
        if all_n >= 20:
            avg_pf = sum(pfs)/max(1,len(pfs))
            results.append({"candidate":cand["name"],"stop":cand["stop_atr"],"tp":cand["tp_rr"],
                            "net":round(net,2),"avg_pf":round(avg_pf,2),"trades":all_n,
                            "avg_dd":round(sum(dds)/max(1,len(dds)),2)})
    results.sort(key=lambda s:(s["net"]>0, s["avg_pf"]), reverse=True)
    pos = [r for r in results if r["net"]>0 and r["trades"]>=30]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"generated":time.time(),"population":len(pop),
                               "evaluated":len(results),"positive":pos,
                               "all":results[:40]}, indent=2))
    print(f"[factory-WIDE] done in {time.time()-t0:.0f}s; evaluated {len(results)} "
          f"({len(pop) if False else len(results)} with >=20 trades); "
          f"NET-POSITIVE (>=30 trades): {len(pos)}", flush=True)
    print("=== RANKED (real) ===")
    for r in results[:25]:
        mark="*" if r in pos else " "
        print(f"{mark} {r['candidate']:16} stop{r['stop']:.1f}/tp{r['tp']:.1f} "
              f"net=${r['net']:+.0f} avgPF={r['avg_pf']:.2f} trades={r['trades']} "
              f"dd={r['avg_dd']:.1f}%")

if __name__=="__main__":
    main()
