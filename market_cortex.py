#!/usr/bin/env python3
"""Market Intelligence Cortex — gives the trading brain a view of the WORLD.

Runs 24/7 on the VPS. Every REFRESH_INTERVAL it:

  1. pulls a lightweight set of live market context for the traded symbols
     (risk-on/off regime, recent candle structure, volatility, and — when
     reachable — headline/news context), using the SAME multi-source data
     pipeline the bot uses, so it is always grounded in the same feed it
     trades.

  2. LLM-distills that raw context + the bot's own recent outcomes into a
     compact `market_brief.json` with:
         - regime         : risk_on / risk_off / ranging / volatile
         - direction_bias : per-symbol lean (if any)
         - avoid_news     : whether high-impact news is near
         - advisory       : 1-3 short action items for the decider
         - freshness      : timestamp

  3. Writes the brief where `brain.decide()` / the bot's live_loop reads it,
     so the TAKE/SKIP decision is informed by the outside world, not just the
     signal + journal.

Design rules:
  * NEVER fabricates data — it only summarizes what the data feed actually
    returned; a fetch failure yields an empty/none advisory, never invented
    news.
  * NEVER blocks the bot: a stale/absent brief degrades gracefully to
    "no external signal" and the deterministic + LLM decide path stands.
  * Cheap by design: bounded tokens (model passthrough), only refreshes on
    interval, no infinite loops inside a cycle.
"""
from __future__ import annotations
import json, os, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/root/jarvis-bots")
BOT_DIR = ROOT / "the5ers-funded-bot"
BRIEF_PATH = BOT_DIR / "data_cache" / "market_brief.json"
SYMBOLS = ["AUDUSD=X", "EURAUD=X", "GBPAUD=X", "GBPUSD=X", "EURUSD=X", "GC=F", "NQ=F"]

def _load_key_and_base() -> tuple[str, str]:
    """Resolve the WORKING LLM key + OmniRoute base, matching the rest of the
    Jarvis stack (services run NOUS_API_KEY from their Environment + local
    OmniRoute at 127.0.0.1:20128/v1). Falls back to env, then Kotak
    credentials.env."""
    # 1) explicit env (matches jarvis-* service Environment lines)
    base = os.environ.get("OMNIROUTE_BASE_URL", "")
    key = os.environ.get("NOUS_API_KEY", "")
    if "20128" in base or key:
        return key, base
    # 2) the evolve/skill service EnvironmentFile
    for ef in ["/root/.omniroute/.env"]:
        try:
            for line in Path(ef).read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.startswith("NOUS_API_KEY=") and not key:
                    key = line.split("=", 1)[1].strip().strip('"').strip("'")
        except Exception:
            continue
    # 3) kotak credentials.env
    for p in [
        BOT_DIR.parent / "kotak-neo-bot" / "config" / "credentials.env",
        BOT_DIR / "config" / "credentials.env",
    ]:
        try:
            for line in p.read_text(encoding="utf-8").splitlines():
                if line.startswith("NOUS_API_KEY=") and not key:
                    key = line.split("=", 1)[1].strip().strip('"').strip("'")
        except Exception:
            continue
    if not base:
        base = "http://127.0.0.1:20128/v1"
    return key, base


API_KEY, LLM_BASE = _load_key_and_base()
LLM_MODEL = os.environ.get("INTEL_MODEL", "nous/deepseek/deepseek-v4-flash")
LLM_URL = f"{LLM_BASE.rstrip('/')}/chat/completions"

REFRESH_INTERVAL = int(os.environ.get("INTEL_REFRESH", 3600))  # 1h default


def _ts() -> str:
    return datetime.now(timezone.utc).isoformat()


def fetch_context_for(sym: str, interval: str = "1h", bars: int = 48) -> dict:
    """Pull recent structure/volatility for one symbol via the bot's own data
    pipeline (multi-source fallback). Returns {} on failure — never invented."""
    try:
        import sys
        sys.path.insert(0, str(BOT_DIR))
        if sym.upper().endswith("=X") or sym.upper() in ("GC=F", "NQ=F", "XAUUSD", "XAU", "BTC-USD", "ETH-USD"):
            from data import fetch_gold_klines as _f
        else:
            from data import fetch_klines as _f
        candles = _f(interval, bars, symbol=sym)
        if not candles:
            return {}
        closes = [c.close for c in candles]
        highs = [c.high for c in candles]
        lows = [c.low for c in candles]
        last = closes[-1]
        prev = closes[-8] if len(closes) >= 8 else closes[0]
        chg_pct = (last - prev) / prev * 100.0 if prev else 0.0
        spread = max(highs[-20:]) - min(lows[-20:])
        atr_pct = spread / last * 100.0 if last else 0.0
        return {"symbol": sym, "last": round(last, 5), "chg_20pct": round(chg_pct, 3),
                "range_atr_pct": round(atr_pct, 3), "ts": _ts()}
    except Exception:
        return {}


FEED_URLS = {
    "bbc_business": "https://feeds.bbci.co.uk/news/business/rss.xml",
    "investing_fx": "https://www.investing.com/rss/news_1.rss",
    "investing_news": "https://www.investing.com/rss/news_25.rss",
    "reuters_markets": "https://in.reuters.com/rssFeed/marketsNews",
}


def fetch_news_headlines(limit: int = 6) -> list[str]:
    """Pull live finance news headlines via agent-reach (rss) so the brain
    sees REAL events, not just candle shape. Handles per-feed failure and
    DNS-blocked feeds gracefully — never invents headlines."""
    import subprocess
    out = []
    for name, url in FEED_URLS.items():
        try:
            r = subprocess.run(["agent-reach", "get", "rss", url, "--limit", str(limit)],
                               capture_output=True, text=True, timeout=30)
            text = r.stdout
            # crude headline extraction: lines ending .com/... or title lines
            for line in text.splitlines():
                line = line.strip()
                if not line:
                    continue
                if "http" in line or line.startswith("## ") or ("rss.xml" in line):
                    continue
                if len(line) > 15 and "  " not in line[:4] and len(line) < 180:
                    out.append(line[:160])
                if len(out) >= limit * 2:
                    break
        except Exception:
            continue
    # dedupe
    seen, uniq = set(), []
    for h in out:
        if h not in seen:
            seen.add(h); uniq.append(h)
    return uniq[:limit]


def gather(symbols: list[str]) -> dict:
    rows = [fetch_context_for(s) for s in symbols]
    rows = [r for r in rows if r]
    agg = {"symbols": rows,
           "count": len(rows),
           "avg_range_vol_pct": round(sum(r.get("range_atr_pct", 0) for r in rows) / len(rows), 3) if rows else 0.0,
           "ts": _ts()}
    return agg


def llm_brief(raw: dict, recent_lessons: list[str]) -> dict:
    """Distill raw market context into a compact, honest advisory. Returns a
    minimal brief even when LLM is unavailable (empty advisory = no external
    signal, never invented)."""
    empty = {"regime": "unknown", "direction_bias": {}, "avoid_news": False,
             "advisory": [], "freshness": _ts(), "source": "no_llm"}

    lessons = (recent_lessons or [])[-10:]
    headlines = fetch_news_headlines(6)
    prompt = (
        "You are a quant-market intelligence reader turning raw candle/market "
        "context AND live news headlines into a SHORT trading brief. Use the "
        "headlines ONLY if they are relevant and verbatim-quoted; if none are "
        "relevant, ignore them. Be conservative and honest — if there is no "
        "clear signal, say so. Do NOT invent data, news, or levels; use ONLY "
        "what is in the context. Return STRICT JSON:\n"
        '{"regime":"risk_on|risk_off|ranging|volatile|unknown",'
        '"direction_bias":{"<SYMBOL>":"long|short|neutral"} (only for symbols '
        'with a clear structural lean, else empty object),'
        '"avoid_news":bool,"advisory":["1-3 short action items"],'
        '"confidence":0.0-1.0}\n'
        "Context: " + json.dumps(raw) +
        "\nLive news headlines (verbatim): " + json.dumps(headlines) +
        "\nRecent bot lessons: " + json.dumps(lessons)
    )
    if not API_KEY:
        empty["freshness"] = _ts()
        return empty
    body = json.dumps({"model": LLM_MODEL, "messages": [
        {"role": "system",
         "content": "Precise market-brief formatter. Strict JSON only."},
        {"role": "user", "content": prompt}],
        "max_tokens": 300, "temperature": 0.2}).encode()
    try:
        req = urllib.request.Request(
            LLM_URL, data=body,
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {API_KEY}"})
        with urllib.request.urlopen(req, timeout=20) as r:
            content = json.loads(r.read())["choices"][0]["message"]["content"]
        s, e = content.find("{"), content.rfind("}") + 1
        if s >= 0 and e > s:
            parsed = json.loads(content[s:e])
            parsed["freshness"] = _ts()
            parsed["source"] = "llm"
            return parsed
    except Exception:
        pass
    empty["freshness"] = _ts()
    return empty


def read_recent_lessons(limit: int = 10) -> list[str]:
    path = ROOT / "ctl" / "evolve" / "the5ers-funded.outcomes.jsonl"
    out = []
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        try:
            rec = json.loads(line)
            if rec.get("lesson"):
                out.append(rec["lesson"])
        except Exception:
            continue
    return out[-limit:]


def main() -> None:
    print(f"[intel-cortex] starting; refresh {REFRESH_INTERVAL}s", flush=True)
    while True:
        try:
            raw = gather(SYMBOLS)
            news = fetch_news_headlines(6)
            brief = llm_brief(raw, read_recent_lessons())
            BRIEF_PATH.parent.mkdir(parents=True, exist_ok=True)
            brief["raw_summary"] = {k: raw.get(k) for k in ("count", "avg_range_vol_pct")}
            brief["news_headlines"] = news
            BRIEF_PATH.write_text(json.dumps(brief, indent=2) + "\n", encoding="utf-8")
            print(f"[intel-cortex] brief@{len(raw)} syms news={len(news)}: "
                  f"{brief.get('regime')} adv={len(brief.get('advisory', []))}", flush=True)
        except Exception as e:
            print(f"[intel-cortex] error: {e}", flush=True)
        try:
            time.sleep(REFRESH_INTERVAL)
        except KeyboardInterrupt:
            break


if __name__ == "__main__":
    main()
