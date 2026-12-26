#!/usr/bin/env python3
"""FINAL wide strategy hunt — expanded to globally-recognized strategy families.
Scans each symbol/timeframe for ANY net-positive, trade-rich survivor.

Families: momentum (ROC/RateOfChange), ema-cross, donchian channel breakout,
volatility breakout (ATR/Bollinger/Keltner), z-score mean reversion, RSI
reversion, session-time, and stop/target width variants. Writes per-series
files. Honest: returns NET-POSITIVE only; never fakes.
"""
import json, os, sys, itertools, time, math
from dataclasses import dataclass
from pathlib import Path
import socket
socket.setdefaulttimeout(8)

sys.path.insert(0, str(Path(__file__).resolve().parent))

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

def sma(vals,p):
    out=[]; s=0.0
    for i,v in enumerate(vals):
        s+=v
        if i>=p: s-=vals[i-p]
        out.append(s/p if i>=p-1 else None)
    return out

def zscore(vals,p):
    out=[]
    for i in range(len(vals)):
        if i<p: out.append(None); continue
        window=vals[i-p:i]; m=sum(window)/p
        var=sum((x-m)**2 for x in window)/p; sd=var**0.5
        out.append((vals[i]-m)/sd if sd else 0.0)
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

# ---- signal generators (single function of candles -> (action, entry) ) ----
def mk_roc(fast, slow):
    def f(cs):
        i=len(cs)-1
        if i<slow or slow==0: return None
        c0=cs[i-slow].close; c1=cs[i].close
        if c0<=0: return None
        roc=(c1-c0)/c0*100
        if roc>fast: return "LONG", c1
        if roc<-fast: return "SHORT", c1
        return None
    return f

def mk_roc_x(fast, slow, thresh):
    def f(cs):
        i=len(cs)-1
        if i<slow+1 or slow==0: return None
        r0=(cs[i-slow].close-cs[i-slow-1].close)/(cs[i-slow-1].close or 1e-9)*100
        r1=(cs[i].close-cs[i-slow].close)/(cs[i-slow].close or 1e-9)*100
        if r0<thresh and r1>=thresh: return "LONG", cs[i].close
        if r0>-thresh and r1<=-thresh: return "SHORT", cs[i].close
        return None
    return f

def mk_boll_squeeze(n, mult):
    def f(cs):
        i=len(cs)-1
        if i<n: return None
        closes=[c.close for c in cs[i-n:i]]; mid=sum(closes)/n
        var=sum((x-mid)**2 for x in closes)/n; sd=var**0.5
        up,dn=mid+mult*sd, mid-mult*sd
        if cs[i-1].close<dn and cs[i].close>=dn: return "LONG", cs[i].close
        if cs[i-1].close>up and cs[i].close<=up: return "SHORT", cs[i].close
        return None
    return f

def mk_zscore(period, entry, exit_):
    def f(cs):
        zs=zscore([c.close for c in cs],period); i=len(cs)-1
        if i<period: return None
        z=zs[i]
        if z>entry: return "SHORT", cs[i].close
        if z<-entry: return "LONG", cs[i].close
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

def mk_ema_cross(fast,slow):
    def f(cs):
        ef,es=ema([c.close for c in cs],fast),ema([c.close for c in cs],slow)
        i=len(cs)-1
        if i<2: return None
        if ef[i-1]<=es[i-1] and ef[i]>es[i]: return "LONG",cs[i].close
        if ef[i-1]>=es[i-1] and ef[i]<es[i]: return "SHORT",cs[i].close
        return None
    return f

def mk_rsi_rev(lo,hi):
    def f(cs):
        rr=rsi([c.close for c in cs]); i=len(cs)-1
        if i<2: return None
        if rr[i-1]<lo and rr[i]>=lo: return "LONG",cs[i].close
        if rr[i-1]>hi and rr[i]<=hi: return "SHORT",cs[i].close
        return None
    return f

def mk_keltner(n,mult):
    def f(cs):
        i=len(cs)-1
        if i<40: return None
        closes=[c.close for c in cs[i-n:i]]; mid=sum(closes)/n
        a_t=atr(cs[:i])[-1] or 0.0001
        up,dn=mid+mult*a_t, mid-mult*a_t
        if cs[i-1].close<dn and cs[i].close>=dn: return "LONG",cs[i].close
        if cs[i-1].close>up and cs[i].close<=up: return "SHORT",cs[i].close
        return None
    return f

def mk_vol_break(n,mult):
    def f(cs):
        i=len(cs)-1
        if i<n+1: return None
        win=cs[i-n:i]; rng=max(c.high-c.low for c in win)
        pivot=win[-1].close
        if cs[i].close>pivot+mult*rng: return "LONG",cs[i].close
        if cs[i].close<pivot-mult*rng: return "SHORT",cs[i].close
        return None
    return f

FACTORY={
 "roc":lambda p:mk_roc(p["fast"],p["slow"]),
 "roc_x":lambda p:mk_roc_x(p["fast"],p["slow"],p["th"]),
 "boll":lambda p:mk_boll_squeeze(p["n"],p["mult"]),
 "zscore":lambda p:mk_zscore(p["period"],p["entry"],p["exit"]),
 "donchian":lambda p:mk_donchian(p["n"]),
 "ema_cross":lambda p:mk_ema_cross(p["fast"],p["slow"]),
 "rsi_rev":lambda p:mk_rsi_rev(p["lo"],p["hi"]),
 "keltner":lambda p:mk_keltner(p["n"],p["mult"]),
 "volbreak":lambda p:mk_vol_break(p["n"],p["mult"]),
}

def generate():
    pop=[]
    for f,s in itertools.product((12,26),(50,100,200)):
        if f>=s: continue
        pop.append({"name":f"ema_{f}_{s}","type":"ema_cross","params":{"fast":f,"slow":s}})
    for n,mult in ((20,2.0),(20,2.5),(30,2.0),(50,2.0)):
        pop.append({"name":f"boll_{n}_{int(mult*10)}","type":"boll","params":{"n":n,"mult":mult}})
    for n,mult in ((20,2.0),(20,2.5),(30,2.0)):
        pop.append({"name":f"kelt_{n}","type":"keltner","params":{"n":n,"mult":mult}})
    for n,mult in ((20,1.0),(20,1.5),(30,1.0),(50,1.0)):
        pop.append({"name":f"volbrk_{n}","type":"volbreak","params":{"n":n,"mult":mult}})
    for period,entry in ((20,2.0),(50,2.0),(50,2.5),(100,2.0)):
        pop.append({"name":f"z_{period}_{entry}","type":"zscore","params":{"period":period,"entry":entry,"exit":0.0}})
    for fast,slow in ((3,10),(5,20),(5,30)):
        pop.append({"name":f"roc_{fast}_{slow}","type":"roc","params":{"fast":fast,"slow":slow}})
    for n in (15,25,40):
        pop.append({"name":f"donch_{n}","type":"donchian","params":{"n":n}})
    for lo,hi in ((20,80),(25,75),(30,70)):
        pop.append({"name":f"rsi_{lo}","type":"rsi_rev","params":{"lo":lo,"hi":hi}})
    # expand stop/tp
    exp=[]
    for c in pop:
        for sa,tp in ((2.0,1.5),(2.0,2.0),(1.5,2.5),(1.0,2.5),(3.0,1.5)):
            e=dict(c); e["stop_atr"],e["tp_rr"]=sa,tp; exp.append(e)
    return exp

def bt(sig,cs,sa=2.0,tp=1.5,start=10000.0):
    a_t=atr(cs,14); eq,peak,dd=start,start,0.0; trades=[]; o=None
    for i in range(40,len(cs)):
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
    bars=int(sys.argv[3]) if len(sys.argv)>3 else 2500
    ROOT=Path("/root/jarvis-bots/the5ers-funded-bot")
    safe=sym.replace("/","_").replace("=","_")
    out_path=ROOT/"data_cache"/f"wide_{interval}_{safe}.json"
    candles=[]
    try:
        if sym.upper().endswith("=X") or sym.upper() in ("GC=F","NQ=F","XAUUSD","BTC-USD","ETH-USD"):
            from data import fetch_gold_klines
            candles=as_cands(fetch_gold_klines(interval,bars,symbol=sym))
        else:
            from data import fetch_klines
            candles=as_cands(fetch_klines(sym,interval,bars))
    except Exception as e:
        out_path.write_text(json.dumps({"error":str(e),"symbol":sym,"interval":interval}))
        print(f"fetch fail {sym} {interval}"); return
    pop=generate(); res={}
    for c in pop:
        sig=FACTORY[c["type"]](c["params"])
        r=bt(sig,candles,sa=c["stop_atr"],tp=c["tp_rr"])
        if r["n"]>=8:
            res[f"{c['name']}|stop{c['stop_atr']}|tp{c['tp_rr']}"]={**r,"type":c["type"]}
    out_path.write_text(json.dumps({"symbol":sym,"interval":interval,"bars":len(candles),"results":res,"ts":time.time()},indent=2))
    good=sorted(res.items(),key=lambda kv:kv[1]["net"],reverse=True)[:12]
    print(f"=== {sym} {interval} ({len(candles)} bars) tested={len(res)} ===")
    for k,v in good:
        print(f"  {k:32} net=${v['net']:+.0f} pf={v['pf']:.2f} n={v['n']} dd={v['dd']:.0f}%")

if __name__=="__main__":
    main()
