"""Data layer — fetch real market data and compute features (indicators).

Multi-source so the SAME code works on any network:
  - Yahoo query1/query2  (fast, free)  -> primary for laptop/desktop
  - TwelveData REST      (needs TWELVEDATA_API_KEY) -> VPS fallback (Yahoo
    is network-blocked from the Mumbai VPS datacenter IP)
  - Frankfurter ECB      (free, no key) -> last-resort for FX pairs (daily)

A fetch tries sources in order and returns the first that yields candles;
if all fail it raises, so the caller never trades on absent data silently.
"""
from __future__ import annotations
import json
import os
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass


@dataclass
class Candle:
    ts: int
    open: float
    high: float
    low: float
    close: float
    volume: float


def _yahoo_fetch(symbol: str, yint: str, limit: int) -> list[Candle]:
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
           f"?interval={yint}&range=2y")
    last = None
    for host in ("query1", "query2"):
        for attempt in range(3):
            try:
                u = url.replace("query1", host)
                req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=12) as r:
                    d = json.loads(r.read())
                res = d["chart"]["result"][0]
                ts = res["timestamp"]
                q = res["indicators"]["quote"][0]
                out = []
                for i, t in enumerate(ts):
                    o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
                    if None in (o, h, l, c):
                        continue
                    out.append(Candle(int(t), float(o), float(h), float(l), float(c), 0.0))
                return out[-limit:]
            except Exception as e:
                last = e
                time.sleep(1.2 * (attempt + 1))
    raise last


def _twelvedata_fetch(symbol: str, interval: str, limit: int) -> list[Candle]:
    key = os.environ.get("TWELVEDATA_API_KEY")
    if not key:
        raise RuntimeError("TWELVEDATA_API_KEY not set")
    # TwelveData symbols: USD/CAD, EUR/GBP, GC (gold), HG, SI, US500 (S&P), DJI
    tdmap = {"USDCAD=X": "USD/CAD", "EURGBP=X": "EUR/GBP", "AUDUSD=X": "AUD/USD",
             "GBPUSD=X": "GBP/USD", "USDJPY=X": "USD/JPY", "GBPAUD=X": "AUD/GBP",
             "EURAUD=X": "EUR/AUD", "EURUSD=X": "EUR/USD", "GC=F": "XAU/USD",
             "HG=F": "XCU/USD", "SI=F": "XAG/USD", "ES=F": "US500", "YM=F": "DJI"}
    tsym = tdmap.get(symbol, symbol)
    ti = {"1h": "1h", "4h": "4h", "1d": "1day"}.get(interval, "1h")
    q = urllib.parse.urlencode({"symbol": tsym, "interval": ti,
                                "outputsize": limit, "apikey": key})
    req = urllib.request.Request(f"https://api.twelvedata.com/time_series?{q}",
                                 headers={"User-Agent": "prop-bot/2.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        d = json.loads(r.read())
    if d.get("status") != "ok" or not d.get("values"):
        raise RuntimeError(f"twelvedata {symbol}: {d.get('message', d.get('code','?'))}")
    out = []
    for v in d["values"]:  # newest-first
        t = int(time.mktime(time.strptime(v["datetime"], "%Y-%m-%d %H:%M:%S")))
        out.append(Candle(t, float(v["open"]), float(v["high"]), float(v["low"]),
                          float(v["close"]), float(v.get("volume", 0))))
    out.sort(key=lambda c: c.ts)
    return out[-limit:]


def _frankfurter_fetch(symbol: str, limit: int) -> list[Candle]:
    """ECB daily FX via Frankfurter (free, no key). daily-only; last resort.
    Frankfurter quote is base->quote spot; we emit 1 pseudo-candle/day."""
    if not symbol.endswith("=X"):
        raise RuntimeError(f"frankfurter only supports FX pairs, got {symbol}")
    pair = symbol.replace("=X", "")
    if len(pair) != 6:
        raise RuntimeError(f"frankfurter: cannot parse {pair}")
    base, to = pair[:3], pair[3:]
    # ECB daily reference rates, free + no key. Range form NOT the /rates form
    # (that 404s): /v1/{start}..{end}?from=BASE&to=QUOTE
    q = urllib.parse.urlencode({"from": base, "to": to})
    url = f"https://api.frankfurter.dev/v1/2026-01-01..2026-11-10?{q}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        d = json.loads(r.read())
    rates = d.get("rates", {})
    out = []
    for day, quote in rates.items():
        t = int(time.mktime(time.strptime(day, "%Y-%m-%d")))
        px = float(quote[to])
        out.append(Candle(t, px, px, px, px, 0.0))
    out.sort(key=lambda c: c.ts)
    return out[-limit:]


def _gateio_fetch(symbol: str, interval: str, limit: int) -> list[Candle]:
    """Gate.io futures perpetual CFD (works from India VPS where Yahoo is
    blocked). Carries EURUSD_USDT, GBPUSD_USDT, NAS100_USDT (Nasdaq 100)."""
    got = {"EURUSD=X": "EURUSD_USDT", "GBPUSD=X": "GBPUSD_USDT",
           "ES=F": "SP500_USDT", "^GSPC": "SP500_USDT", "NQ=F": "NAS100_USDT",
           "^IXIC": "NAS100_USDT", "NAS100": "NAS100_USDT"}
    if symbol not in got:
        raise RuntimeError(f"gateio: no instrument for {symbol}")
    gi = {"1h": "1h", "4h": "4h", "1d": "1d"}.get(interval, "1h")
    u = (f"https://api.gateio.ws/api/v4/futures/usdt/candlesticks"
         f"?contract={got[symbol]}&interval={gi}&limit={limit}")
    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=12) as r:
        d = json.loads(r.read())  # oldest-first array of {o,h,l,c,t,v}
    out = []
    for b in d:
        out.append(Candle(int(b["t"]), float(b["o"]), float(b["h"]),
                          float(b["l"]), float(b["c"]), float(b.get("v", 0))))
    return out[-limit:]


def _bybit_fetch(symbol: str, interval: str, limit: int) -> list[Candle]:
    """Bybit linear perpetuals (works from India VPS). EURUSDUSDT, GBPUSDUSDT,
    plus crypto like XRPUSDT. Uses /v5/market/kline."""
    got = {"EURUSD=X": "EURUSDUSDT", "GBPUSD=X": "GBPUSDUSDT"}
    if symbol not in got and not (symbol.upper().endswith("USDT")):
        raise RuntimeError(f"bybit: no instrument for {symbol}")
    sym = got.get(symbol, symbol)
    bi = {"1h": "60", "4h": "240", "1d": "D"}.get(interval, "60")
    u = (f"https://api.bybit.com/v5/market/kline"
         f"?category=linear&symbol={sym}&interval={bi}&limit={limit}")
    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=12) as r:
        d = json.loads(r.read())
    if d.get("retCode", -1) != 0:
        raise RuntimeError(f"bybit: {d.get('retMsg','?')}")
    out = []
    for k in d["result"]["list"]:  # newest-first: (ts,o,h,l,c,vol,...)
        out.append(Candle(int(k[0]), float(k[1]), float(k[2]), float(k[3]),
                          float(k[4]), float(k[5])))
    out.sort(key=lambda c: c.ts)
    return out[-limit:]


def _okx_fetch(symbol: str, interval: str, limit: int) -> list[Candle]:
    """OKX SWAP perps (works from India VPS). SPX-USDT-SWAP (S&P 500),
    XAU-USDT-SWAP (gold)."""
    got = {"SPX": "SPX-USDT-SWAP", "^GSPC": "SPX-USDT-SWAP", "ES=F": "SPX-USDT-SWAP",
           "XAU": "XAU-USDT-SWAP", "XAUUSD": "XAU-USDT-SWAP", "GC=F": "XAU-USDT-SWAP"}
    if symbol not in got:
        raise RuntimeError(f"okx: no instrument for {symbol}")
    oi = {"1h": "1H", "4h": "4H", "1d": "1Dutc"}.get(interval, "1H")
    u = (f"https://www.okx.com/api/v5/market/candles"
         f"?instId={got[symbol]}&bar={oi}&limit={limit}")
    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=12) as r:
        d = json.loads(r.read())
    if d.get("code", "-1") != "0" or not d.get("data"):
        raise RuntimeError(f"okx: {d.get('msg','?')}")
    out = []
    for k in d["data"]:  # newest-first: (ts,o,h,l,c,vol,...)
        out.append(Candle(int(k[0]), float(k[1]), float(k[2]), float(k[3]),
                          float(k[4]), float(k[5])))
    out.sort(key=lambda c: c.ts)
    return out[-limit:]


def _fetch_all(symbol: str, interval: str, limit: int) -> list[Candle]:
    # PROP_SKIP_YAHOO=1 (set on the VPS systemd service) jumps straight to the
    # exchanges — Yahoo is IP-blocked from the Mumbai VPS and wasting 70s of
    # retries per symbol. On the laptop (no var) Yahoo stays primary/fast.
    skip_yahoo = os.environ.get("PROP_SKIP_YAHOO") == "1"
    # crypto-style USDT symbols -> Bybit (works everywhere incl India)
    if symbol.upper().endswith("USDT"):
        try:
            return _bybit_fetch(symbol, interval, limit)
        except Exception:
            pass
    if symbol.upper().endswith("=X") or symbol in (
            "XAUUSD", "GOLD", "GC=F", "XAU", "HG=F", "SI=F", "PA=F", "PL=F",
            "ES=F", "NQ=F", "YM=F", "CL=F", "BTC-USD", "ETH-USD",
            "^GSPC", "^IXIC", "^NSEI", "^BSESN", "SPX", "NAS100"):
        yint = {"1h": "1h", "4h": "1d", "1d": "1d"}.get(interval, "1h")
        sources = []
        if not skip_yahoo:
            sources.append(lambda: _yahoo_fetch(symbol, yint, limit))
        sources += [
            lambda: _gateio_fetch(symbol, interval, limit),  # VPS: EURUSD/GBPUSD/indices
            lambda: _bybit_fetch(symbol, interval, limit),   # VPS: EURUSD/GBPUSD
            lambda: _okx_fetch(symbol, interval, limit),     # VPS: SPX/XAU
            lambda: _twelvedata_fetch(symbol, interval, limit),
        ]
        if symbol.upper().endswith("=X"):
            sources.append(lambda: _frankfurter_fetch(symbol, limit))
        last = None
        for src in sources:
            try:
                data = src()
                if data:
                    return data
            except Exception as e:
                last = e
        raise last if last else RuntimeError(f"no source for {symbol}")
    # fallthrough: try Binance perps (some networks), then Bybit
    try:
        url = (f"https://fapi.binance.com/fapi/v1/klines?symbol={symbol}"
               f"&interval={interval}&limit={limit}")
        req = urllib.request.Request(url, headers={"User-Agent": "prop-bot/1.0"})
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.loads(r.read())
        return [Candle(int(k[0]), float(k[1]), float(k[2]), float(k[3]),
                       float(k[4]), float(k[5])) for k in data]
    except Exception:
        pass
    return _bybit_fetch(symbol, interval, limit)


def fetch_klines(symbol: str, interval: str = "1h", limit: int = 200) -> list[Candle]:
    """Multi-source fetch preserving the old signature (Binance for crypto,
    resilient fallback for FX/indices/metals)."""
    return _fetch_all(symbol, interval, limit)


# keep the original name used throughout main.py/backtest/scripts
def fetch_gold_klines(interval: str = "1h", limit: int = 200, symbol: str = "GC=F") -> list[Candle]:
    return _fetch_all(symbol, interval, limit)



class Indicators:
    """Technical indicators used by the strategy (pure, testable functions)."""

    @staticmethod
    def ema(closes: list[float], period: int) -> float:
        if not closes:
            return 0.0
        if len(closes) < period:
            return closes[-1]
        k = 2.0 / (period + 1)
        e = closes[0]
        for c in closes[1:]:
            e = c * k + e * (1 - k)
        return e

    @staticmethod
    def rsi(closes: list[float], period: int = 14) -> float:
        if len(closes) < period + 1:
            return 50.0
        gains = losses = 0.0
        for i in range(1, period + 1):
            ch = closes[i] - closes[i - 1]
            if ch >= 0:
                gains += ch
            else:
                losses -= ch
        if losses == 0:
            return 100.0
        rs = (gains / period) / (losses / period)
        return 100.0 - 100.0 / (1.0 + rs)

    @staticmethod
    def atr(candles: list[Candle], period: int = 14) -> float:
        if len(candles) < period + 1:
            return 0.0
        trs = []
        for i in range(1, len(candles)):
            tr = max(candles[i].high - candles[i].low,
                     abs(candles[i].high - candles[i - 1].close),
                     abs(candles[i].low - candles[i - 1].close))
            trs.append(tr)
        return sum(trs[-period:]) / period

    @staticmethod
    def series(closes, period):
        """Full EMA series for backtesting."""
        out = []
        e = closes[0]
        k = 2.0 / (period + 1)
        for c in closes:
            e = c * k + e * (1 - k)
            out.append(e)
        return out