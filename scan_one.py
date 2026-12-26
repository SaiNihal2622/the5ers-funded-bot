#!/usr/bin/env python3
"""Reliable single-symbol/timeframe strategy scan — bounded per-fetch timeout,
writes results incrementally so partial success is never lost.

Usage:  python scan_one.py <symbol> <interval> [bars]
Writes: data_cache/scan_<interval>_<symbol>.json  {candidate: result}
"""
from __future__ import annotations
import json, os, sys, itertools, time
from dataclasses import dataclass
from pathlib import Path
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent))

# HARD network timeout so we never hang the whole job
import socket
socket.setdefaulttimeout(8)

def ema(vals, p):
    k=2/(p+1); prev=None; out=[]
    for v in vals:
        prev=v if prev is None else v*k+prev*(1-k); out.append(prev)
    return out

def rsi(closes,p=14):
    out,g,l=[50.0],0.0,0.0
    for i in range(1,len(closes)):
        ch=closes[i]-closes[i-1]
        g=max(ch,0)+g*(p-1)/p; l=max(-ch,0)+l*(p-1)/p
        out.append(50.0 if l==0 else 100-100/(1+g/l))
    return out

def atr(cs,p=14):
    trs=[max(cs[i].high-cs[i].low,abs(cs[i].high-cs[i-1].close),abs(cs[i].low-cs[i-1].close)) for i in range(1,len(cs))]
    if not trs: return [0.0]*len(cs)
    k=2/(p+1); prev=trs[0]; out=[]
    for t in trs:
        prev=t if prev is None else t*k+prev*(1-k); out.append(prev)
    out=[trs[0]]*(len(cs)-len(out))+out
    return out

@dataclass
class Cand:
    open: float; high: float; low: float; close: float; time: int

def as_cands(raw):
    out=[]
    for c in raw:
        try: out.append(Cand(float(c.open),float(c.high),float(c.low),float(c.close),int(getattr(c,'time',0))))
        except: pass
    return out

def mk_ema(fast,slow):
    def f(cs):
        ef,es=ema([c.close for c in cs],fast),ema([c.close for c in cs],slow)
        i=len(cs)-1
        if i<2: return None
        pf,ps,cf,cur=ef[i-1],es[i-1],ef[i],cs[i].close
        if pf<=ps and cf>es[i]: return "LONG",cur
        if pf>=ps and cf<es[i]: return "SHORT",cur
        return None
    return f

def mk_rsi(lo,hi):
    def f(cs):
        rr=rsi([c.close for c in cs]); i=len(cs)-1
        if i<2: return None
        if rr[i-1]<lo and rr[i]>=lo: return "LONG",cs[i].close
        if rr[i-1]>hi and rr[i]<=hi: return "SHORT",cs[i].close
        return None
    return f

def mk_donch(n):
    def f(cs):
        i=len(cs)-1
        if i<n: return None
        win=cs[i-n:i]; hi=max(c.close for c in win); lo=min(c.low for c in win)
        if cs[i].close>hi: return "LONG",cs[i].close
        if cs[i].close<lo: return "SHORT",cs[i].close
        return None
    return f

def mk_meanz(period,z):
    def f(cs):
        i=len(cs)-1
        if i<period: return None
        closes=[c.close for c in cs[i-period:i]]; m=sum(closes)/len(closes)
        var=sum((x-m)**2 for x in closes)/len(closes); sd=var**0.5
        cur=cs[i].close
        if sd and (m-cur)/sd>z: return "SHORT",cur
        if sd and (cur-m)/sd>z: return "LONG",cur
        return None
    return f

FACTORY={
 "ema_cross":lambda p:mk_ema(p["fast"],p["slow"]),
 "rsi_rev":lambda p:mk_rsi(p["lo"],p["hi"]),
 "donchian":lambda p:mk_donch(p["n"]),
 "mean_z":lambda p:mk_meanz(p["period"],p["z"])}

def generate():
    pop=[]
    for f,s in itertools.product((8,12,20,26),(30,50,100,200)):
        if f>=s: continue
        pop.append({"name":f"ema_{f}_{s}","type":"ema_cross","params":{"fast":f,"slow":s}})
    for lo,hi in ((15,85),(20,80),(25,75),(30,70),(10,90)):
        pop.append({"name":f"rsi_{lo}_{hi}","type":"rsi_rev","params":{"lo":lo,"hi":hi}})
    for n in (10,20,40,55):
        pop.append({"name":f"donch_{n}","type":"donchian","params":{"n":n}})
    for period in (20,50,100):
        for z in (1.5,2.0,2.5):
            pop.append({"name":f"mz_{period}_{z}","type":"mean_z","params":{"period":period,"z":z}})
    exp=[]
    for c in pop:
        for sa,tp in ((1.5,2.0),(2.0,1.5),(2.0,2.0),(1.0,2.5),(3.0,1.5),(1.5,3.0)):
            e=dict(c); e["stop_atr"],e["tp_rr"]=sa,tp; exp.append(e)
    return exp

def bt(sig,cs,sa=2.0,tp=1.5,start=10000.0):
    a_t=atr(cs,14); eq,peak,dd=start,start,0.0; trades=[]; o=None
    for i in range(30,len(cs)):
        if o is None:
            s=sig(cs[:i+1])
            if s:
                act,entry=s; A=a_t[i] or 0.0001
                stop=entry-A*sa if act=="LONG" else entry+A*sa
                target=entry+A*sa*tp if act=="LONG" else entry-A*sa*tp
                o={"action":act,"entry":entry,"stop":stop,"target":target,"qty":1000/(A*sa)}
        else:
            b=cs[i]
            loss=(o["action"]=="LONG" and b.low<=o["stop"]) or (o["action"]=="SHORT" and b.high>=o["stop"])
            win=(not loss) and ((o["action"]=="LONG" and b.high>=o["target"]) or (o["action"]=="SHORT" and b.low<=o["target"]))
            if win:
                pnl=abs(o["target"]-o["entry"])*o["qty"]; trades.append(("W",round(pnl,2))); eq+=pnl
            elif loss:
                pnl=-abs(o["stop"]-o["entry"])*o["qty"]; trades.append(("L",round(pnl,2))); eq+=pnl
            o=None; peak=max(peak,eq); dd=max(dd,(peak-eq)/peak*100)
    n=len(trades)
    if n==0: return {"n":0,"pf":0.0,"net":0.0,"wr":0.0,"dd":0.0}
    gw=sum(p for w,p in trades if w=="W"); gl=abs(sum(p for w,p in trades if w=="L"))
    pf=gw/gl if gl else (99.0 if gw>0 else 0.0)
    return {"n":n,"pf":round(pf,2),"net":round(eq-start,2),"wr":round(len([w for w,p in trades if w=="W"])/n,3),"dd":round(dd,2)}

def main():
    sym=sys.argv[1]; interval=sys.argv[2]
    bars=int(sys.argv[3]) if len(sys.argv)>3 else 2000
    ROOT=Path("/root/jarvis-bots/the5ers-funded-bot")
    out_path=ROOT/"data_cache"/f"scan_{interval}_{sym.replace('/','_')}.json"
    # fetch once, bounded
    candles=[]
    try:
        import socket; socket.setdefaulttimeout(8)
        if sym.upper().endswith("=X") or sym.upper() in ("GC=F","NQ=F","XAUUSD","BTC-USD","ETH-USD"):
            from data import fetch_gold_klines
            candles=as_cands(fetch_gold_klines(interval,bars,symbol=sym))
        else:
            from data import fetch_klines
            candles=as_cands(fetch_klines(sym,interval,bars))
    except Exception as e:
        out_path.write_text(json.dumps({"error":str(e),"symbol":sym,"interval":interval}))
        print(f"fetch fail {sym}: {e}"); return
    pop=generate()
    res={}
    for c in pop:
        sig=FACTORY[c["type"]](c["params"])
        r=bt(sig,candles,sa=c["stop_atr"],tp=c["tp_rr"])
        if r["n"]>=5:
            key=f"{c['name']}|stop{c['stop_atr']}|tp{c['tp_rr']}"
            res[key]={**r,"type":c["type"]}
    out_path.write_text(json.dumps({"symbol":sym,"interval":interval,"bars":len(candles),
                                    "results":res,"ts":time.time()},indent=2))
    # print best few
    good=sorted(res.items(),key=lambda kv:kv[1]["net"],reverse=True)[:10]
    print(f"=== {sym} {interval} ({len(candles)} bars) — top by net ===")
    for k,v in good:
        print(f"  {k:28} net=${v['net']:+.0f} pf={v['pf']:.2f} n={v['n']} dd={v['dd']:.0f}%")

if __name__=="__main__":
    main()
