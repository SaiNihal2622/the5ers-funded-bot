#!/usr/bin/env python3
"""Jarvis Feedback Bridge — closes the loop between bot outcomes and the brain.

Every bot calls `record_outcome(...)` when it settles a trade (real or paper),
writing a real outcome row the evolve-daemon can synthesize.  Every bot also
calls `poll_actions(bot_name)` each loop; the brain's control signals
(PAUSE / RESUME / RISK_SCALE / SYMBOLS / STRATEGY / STOP) are translated into
concrete per-bot directives the bot actually applies.

This is the glue that makes the system "think AND do" instead of "think and
write files nobody reads".
"""
from __future__ import annotations
import json, os, time, uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(os.environ.get("JARVIS_BOTS_ROOT", "/root/jarvis-bots"))
EVOLVE_DIR = ROOT / "ctl" / "evolve"
SIGNALS_DIR = ROOT / "ctl" / "signals"
# each bot's own data_cache is where IT polls its directive file
STAMP_FORMAT = "%Y-%m-%dT%H:%M:%S%z"


def _ts():
    return datetime.now(timezone.utc).isoformat()


def record_outcome(bot: str, outcome: str, pnl: float = 0.0, lesson: str = "",
                   meta: dict | None = None) -> dict:
    """Append one real outcome row for a bot so the evolve-daemon sees it.

    Args:
        bot:   bot/symbol-source name, e.g. "the5ers-funded", "kotak".
        outcome: short tag e.g. "win", "loss", "cycle_complete", "guard_trigger".
        pnl:   realized P&L for this outcome (can be 0 for non-PnL events).
        lesson: optional string lesson for the brain to learn from.
    """
    EVOLVE_DIR.mkdir(parents=True, exist_ok=True)
    rec = {
        "timestamp": _ts(),
        "bot": bot,
        "outcome": outcome,
        "pnl": pnl,
        "lesson": lesson,
        "id": uuid.uuid4().hex[:12],
    }
    if meta:
        rec["meta"] = meta
    path = EVOLVE_DIR / f"{bot}.outcomes.jsonl"
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def latest_outcomes(bot: str, limit: int = 25) -> list[dict]:
    path = EVOLVE_DIR / f"{bot}.outcomes.jsonl"
    out = []
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out[-limit:]


def decode_actions(signal_json: str | dict) -> list[dict]:
    """Turn a broadcast/control signal into concrete, bot-actionable directives."""
    try:
        sig = json.loads(signal_json) if isinstance(signal_json, str) else signal_json
    except Exception:
        return []
    action = str(sig.get("action", "")).upper()
    payload = sig.get("payload") or {}
    # Also honor top-level directive keys (jarvis_insight_to_action writes a
    # flat directive like {"risk_scale": 0.7, "reason": ...}, no nested payload).
    both = {}
    both.update(payload)
    for k in ("risk_scale", "symbols", "strategy", "trade", "action"):
        if k in sig and k not in both:
            both[k] = sig[k]
    payload = both
    out = []
    # Scale-down / leverage / risk directives from brain insights or dashboards
    risk = payload.get("risk_scale")
    if risk:
        try:
            out.append({"type": "RISK_SCALE", "value": float(risk),
                        "reason": payload.get("reason", "brain directive")})
        except (TypeError, ValueError):
            pass
    ls = payload.get("symbols")
    if isinstance(ls, list) and ls:
        out.append({"type": "SYMBOLS", "symbols": [str(x) for x in ls],
                    "reason": payload.get("reason", "brain directive")})
    strat = payload.get("strategy")
    if isinstance(strat, str) and strat:
        out.append({"type": "STRATEGY", "strategy": strat,
                    "reason": payload.get("reason", "brain directive")})
    tradeable = payload.get("trade")
    if tradeable in (False, "off", "pause", "PAUSE"):
        out.append({"type": "PAUSE", "reason": payload.get("reason", "human/dash")})
    if tradeable in (True, "on", "resume", "RESUME"):
        out.append({"type": "RESUME", "reason": payload.get("reason", "human/dash")})
    # Legacy action passthrough
    if action in {"PAUSE", "RESUME", "STOP", "FLAT_ALL"} and action not in {a["type"] for a in out}:
        out.append({"type": action, "reason": payload.get("reason", "control")})
    return out


def poll_actions(bot: str, signal_path: Path | None = None,
                 apply_directive=None) -> list[dict]:
    """Check the bot's directive file and decode brain signals.

    The signal-writer fans ctl/signals/*.signal.json into each bot's
    data_cache/agent_signal.json.  We read that, decode it, and optionally
    route each directive to a callback.  Returns the decoded list (so callers
    that prefer inline handling can apply it themselves).
    """
    path = signal_path or (ROOT / bot.replace("/", "_") / "data_cache" / "agent_signal.json")
    # Authoritative brain channel first: brain_directive.json is written only
    # by jarvis_insight_to_action.py and never touched by the broadcaster.
    _dir = None
    cn = bot.replace("-bot", "").replace("_", "-")
    for d in sorted(ROOT.iterdir()):
        if d.is_dir() and (d.name == bot or d.name == bot + "-bot" or
                           d.name.replace("-bot", "") == cn):
            _dir = d
            if d.name == bot + "-bot":
                break
    if _dir is not None:
        bd = _dir / "data_cache" / "brain_directive.json"
        if bd.exists():
            path = bd
    try:
        raw = path.read_text(encoding="utf-8", errors="ignore")
        actions = decode_actions(raw)
    except Exception:
        return []
    if actions and apply_directive:
        for a in actions:
            try:
                apply_directive(a)
            except Exception as e:
                print(f"[feedback:{bot}] apply failed {a.get('type')}: {e}", flush=True)
    return actions


def health_bytes() -> bytes:
    """Compact health payload the dashboard can render."""
    import json as _j
    return _j.dumps({
        "feedback_bridge": "ok",
        "ts": _ts(),
        "evolve_dir": str(EVOLVE_DIR),
    }, indent=2).encode()


if __name__ == "__main__":
    import sys
    # CLI: python jarvis_feedback.py record <bot> <outcome> <pnl> "<lesson>"
    argv = sys.argv[1:]
    if argv and argv[0] == "record" and len(argv) >= 3:
        bot, outcome = argv[1], argv[2]
        pnl = float(argv[3]) if len(argv) >= 4 and argv[3] else 0.0
        lesson = argv[4] if len(argv) >= 5 else ""
        r = record_outcome(bot, outcome, pnl, lesson)
        print(json.dumps(r, indent=2))
    elif argv and argv[0] == "poll":
        bot = argv[1] if len(argv) > 1 else "the5ers-funded"
        print(json.dumps(poll_actions(bot), indent=2))
    else:
        print(__doc__)
