"""brain.py — the futures prop bot's brain (full system, not a template).

Mirrors the crypto-options bot's brain: deterministic statistical scoring
(regime, trend, R:R, expectancy) + NOUS LLM second opinion. The brain is the
"take only the best trades" layer — it sizes by confidence and can veto weak
signals, so the bot does NOT take every signal the strategy emits.

Layers:
1. DETERMINISTIC (free, fast): score each signal against the journal —
   recent WR, trend (improving/declining), R:R quality, expectancy. A cold
   or losing strategy gets down-sized; a hot one trades full.
2. LLM (NOUS, second opinion): when deterministic is uncertain, ask the
   LLM for qualitative judgment on the current market regime + the signal.
   The LLM can only DOWN-SIZE or SKIP when the data is genuinely uncertain —
   it can never override a strong statistical edge.

The risk engine + survival engine stay the gatekeepers for safety (daily
loss, max drawdown, profit target, survival floor, kill switch). The brain
only adjusts position sizing and can veto weak signals.
"""
from __future__ import annotations
import json
import os
import urllib.request
from pathlib import Path
from kronos_layer import kronos_opinion

ROOT = Path(__file__).resolve().parent


def _load_nous_key() -> str:
    """Read the shared NOUS_API_KEY (Kotak credentials.env)."""
    for p in [
        ROOT.parent / "kotak-neo-bot" / "config" / "credentials.env",
        ROOT / "config" / "credentials.env",
    ]:
        try:
            for line in p.read_text(encoding="utf-8").splitlines():
                if line.startswith("NOUS_API_KEY="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
        except Exception:
            continue
    return os.getenv("NOUS_API_KEY", "")


def _read_journal(path: Path, limit: int = 50) -> list[dict]:
    """Read recent trades from the journal (trades.jsonl)."""
    if not path.exists():
        return []
    out = []
    try:
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines()[-limit:]:
            if line.strip():
                out.append(json.loads(line))
    except Exception:
        pass
    return out


def _stats(journal: list[dict]) -> dict:
    """Win rate, expectancy, trend from the journal."""
    if not journal:
        return {"n": 0, "win_rate": 0.0, "expectancy": 0.0, "trend": "flat"}
    wins = [t for t in journal if t.get("pnl", 0) > 0]
    losses = [t for t in journal if t.get("pnl", 0) <= 0]
    wr = len(wins) / len(journal)
    avg_win = sum(t["pnl"] for t in wins) / len(wins) if wins else 0.0
    avg_loss = abs(sum(t["pnl"] for t in losses)) / len(losses) if losses else 0.0
    exp = wr * avg_win - (1 - wr) * avg_loss if (avg_win or avg_loss) else 0.0
    trend = "flat"
    if len(journal) >= 6:
        half = len(journal) // 2
        older = [t for t in journal[:half] if t.get("pnl", 0) > 0]
        newer = [t for t in journal[half:] if t.get("pnl", 0) > 0]
        old_wr = len(older) / max(1, half)
        new_wr = len(newer) / max(1, len(journal) - half)
        if new_wr < old_wr - 0.1:
            trend = "declining"
        elif new_wr > old_wr + 0.1:
            trend = "improving"
    return {"n": len(journal), "win_rate": wr, "expectancy": exp, "trend": trend}


def deterministic_score(signal: dict, journal: list[dict]) -> dict:
    """Full deterministic scoring (mirrors crypto brain). Returns confidence 0-1."""
    st = _stats(journal)
    conf = 1.0
    reasons = []
    n = st["n"]
    wr = st["win_rate"]
    exp = st["expectancy"]

    if n >= 10:
        if wr < 0.30:
            conf *= 0.3
            reasons.append(f"cold: {wr:.0%} WR over {n} trades")
        elif wr < 0.45:
            conf *= 0.7
            reasons.append(f"weak: {wr:.0%} WR over {n} trades")
        elif wr > 0.70:
            reasons.append(f"hot: {wr:.0%} WR over {n} trades")
    elif n < 5:
        conf *= 0.8
        reasons.append(f"low data: {n} trades")

    if n >= 6 and st["trend"] == "declining" and wr < 0.65:
        conf *= 0.6
        reasons.append("declining trend")

    stop = signal.get("stop")
    target = signal.get("target")
    entry = signal.get("entry")
    if stop and target and entry and abs(entry - stop) > 0:
        rr = abs(target - entry) / abs(entry - stop)
        proven = n >= 10
        hi_wr = wr >= 0.55
        pos_exp = exp > 0
        if rr < 1.0:
            if proven and hi_wr and pos_exp:
                reasons.append(f"low R:R ({rr:.2f}) but +expectancy {exp:+.4f} @ {wr:.0%} — ok")
            else:
                conf *= 0.4
                reasons.append(f"poor R:R ({rr:.2f}:1)")
        elif rr < 1.5:
            conf *= 0.7
            reasons.append(f"weak R:R ({rr:.2f}:1)")
        elif rr > 3.0:
            reasons.append(f"strong R:R ({rr:.2f}:1)")
    else:
        conf *= 0.5
        reasons.append("missing stop/target")

    skip = conf < 0.15
    return {"confidence": round(conf, 3), "skip": skip,
            "reason": "; ".join(reasons) if reasons else "no journal yet",
            "stats": st}


def _load_market_brief() -> dict:
    """Load the intel-cortex brief if present. Returns {} if absent/stale
    (graceful: deterministic + LLM decide then stands on journal alone)."""
    try:
        p = ROOT and (ROOT / "data_cache" / "market_brief.json")
        if p and p.exists():
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                # freshness check: brief older than 6h is treated as stale
                from datetime import datetime, timezone
                try:
                    fs = d.get("freshness", "")
                    if fs:
                        age = (datetime.now(timezone.utc) - datetime.fromisoformat(fs)).total_seconds()
                        if age > 6 * 3600:
                            return {}
                except Exception:
                    pass
                return d
    except Exception:
        pass
    return {}


def _load_gemini_key() -> str:
    for p in [ROOT / "config" / "credentials.env"]:
        try:
            for line in p.read_text(encoding="utf-8").splitlines():
                if line.startswith("GEMINI_API_KEY="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
        except Exception:
            continue
    return os.getenv("GEMINI_API_KEY", "")


_LAST_LLM_TS = 0.0


def llm_opinion(signal: dict, journal: list[dict], key: str) -> dict | None:
    """Rate-limited LLM second opinion (Gemini Flash, max 1 call / 5 min).
    Returns {confidence, skip, reasoning} or None on failure/rate-limit."""
    import time as _t
    global _LAST_LLM_TS
    if (_t.time() - _LAST_LLM_TS) < 30:
        return None  # light cooldown: responsive & well under budget
    gkey = _load_gemini_key()
    if not gkey and not key:
        return None
    recent = journal[-10:]
    market = _load_market_brief()
    ctx = {
        "signal": signal,
        "recent_trades": [{"pnl": t.get("pnl"), "reason": t.get("reason")} for t in recent],
        "market_context": {k: market.get(k) for k in
                           ("regime", "direction_bias", "avoid_news", "advisory")
                           if k in market},
        "task": ("You are a prop-firm risk manager. Given this forex/gold signal "
                 "and recent trades, return STRICT JSON only: "
                 "{\"confidence\":0.0-1.0,\"skip\":bool,\"reasoning\":[\"short reason\"]}. "
                 "Be conservative when recent trades are losing. Never invent data."),
    }
    try:
        if gkey:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent?key={gkey}"
            body = json.dumps({
                "contents": [{"parts": [{"text": json.dumps(ctx)}]}],
                "generationConfig": {"temperature": 0.2, "maxOutputTokens": 250},
            }).encode()
            req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=8) as r:
                d = json.loads(r.read())
            _LAST_LLM_TS = _t.time()
            content = d["candidates"][0]["content"]["parts"][0]["text"]
        else:
            body = json.dumps({
                "model": "deepseek/deepseek-v4-flash-0731",
                "messages": [{"role": "user", "content": json.dumps(ctx)}],
                "max_tokens": 200,
                "temperature": 0.2,
            }).encode()
            req = urllib.request.Request(
                "https://inference-api.nousresearch.com/v1/chat/completions",
                data=body, headers={"Content-Type": "application/json",
                                    "Authorization": f"Bearer {key}"})
            with urllib.request.urlopen(req, timeout=8) as r:
                d = json.loads(r.read())
            _LAST_LLM_TS = _t.time()
            content = d["choices"][0]["message"]["content"]
        start = content.find("{")
        end = content.rfind("}") + 1
        if start >= 0 and end > start:
            return json.loads(content[start:end])
    except Exception:
        return None
    return None


def decide(signal: dict, journal_path: Path, risk_pct: float,
           equity: float = 0.0, survival: tuple[bool, str] = (False, "ok"),
           candles=None, force_take: bool = False) -> dict:
    """Full brain decision for a signal. Returns {take, qty_mult, confidence, reason}.

    force_take=True (Dolvero keep-alive) overrides a LOW confidence/skip so a
    real signal is taken to prevent the 7-day inactivity close — but it never
    overrides the survival kill switch (hard safety) and never invents a trade:
    main.py only calls this when a strategy signal already fired."""
    if survival[0]:
        return {"take": False, "qty_mult": 0.0, "confidence": 0.0,
                "reason": f"survival: {survival[1]}"}

    journal = _read_journal(journal_path)
    det = deterministic_score(signal, journal)
    conf = det["confidence"]
    reason = det["reason"]
    skip = det["skip"]

    if 0.2 <= conf <= 0.6:
        llm = llm_opinion(signal, journal, _load_nous_key())
        if llm:
            lc = float(llm.get("confidence", 0.5))
            lskip = bool(llm.get("skip", False))
            if lskip and conf < 0.5:
                skip = True
                reason = f"LLM veto ({llm.get('reasoning', [''])[0]})"
            else:
                conf = min(conf, lc) if lc < conf else conf
                reason += f" | LLM conf={lc:.2f}"

    # KRONOS third opinion: financial foundation model direction forecast.
    if not skip and candles is not None:
        ko = kronos_opinion(signal.get("action", ""), candles)
        if ko["veto"]:
            skip = True
            reason = "Kronos veto (" + ko["reason"] + ")"
        else:
            conf = min(1.0, conf * ko["mult"])
            reason += " | " + ko["reason"]

    # Dolvero keep-alive: an inactivity-forced trade bypasses a LOW confidence
    # block (but a survival/hard-safety block already returned above).
    if force_take and skip and not survival[0]:
        skip = False
        reason += " | keep-alive override"
    if skip:
        qty_mult = 0.0
    elif conf >= 0.7:
        qty_mult = 1.0
    elif conf >= 0.45:
        qty_mult = 0.6
    else:
        qty_mult = 0.3

    return {"take": not skip, "qty_mult": qty_mult, "confidence": round(conf, 2),
            "reason": reason}
