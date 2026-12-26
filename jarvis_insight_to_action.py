#!/usr/bin/env python3
"""Wire the evolve-daemon insights back into a real bot directive.

The evolve-daemon currently broadcasts EVOLVE_INSIGHT / EVOLVE_STATS to
ctl/signals/.  The signal-writer fans that into each bot's
data_cache/agent_signal.json.  But the bot's poll_actions() decodes concrete
directives (PAUSE/RISK_SCALE/SYMBOLS/STRATEGY), not insight prose.

This helper formats LLM insights into actionable directives and routes them to
a target bot's agent_signal.json so the bot actually applies them.

Usage:
    jarvis_insight_to_action.py <bot> --risk-scale 0.7 [--reason "..."]
    jarvis_insight_to_action.py <bot> --symbols GBPUSD,AUDUSD [--reason "..."]
    jarvis_insight_to_action.py <bot> --strategy meanrev [--reason "..."]
    jarvis_insight_to_action.py <bot> --pause [--reason "..."]
"""
from __future__ import annotations
import json, sys, os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/root/jarvis-bots")


def bot_data_dir(bot: str) -> Path:
    """Resolve the ACTUAL bot directory, preferring the `-bot` suffixed dir.

    Some legacy runs created /root/jarvis-bots/<bot> (no -bot) as empty debris;
    the live services all live under /root/jarvis-bots/<bot>-bot/.  Prefer the
    directory that actually carries a data_cache/.outcomes history and the
    `-bot` suffix, so we never write directives into a stale dir the bot won't
    read.
    """
    cn = bot.replace("-bot", "").replace("_", "-")
    cands = []
    for d in sorted(ROOT.iterdir()):
        if not d.is_dir() or d.name == "ctl":
            continue
        if d.name == bot or d.name == bot + "-bot" or d.name.replace("-bot", "") == cn:
            cands.append(d)
    if not cands:
        return ROOT / (bot + "-bot" if not bot.endswith("-bot") else bot)
    # prefer the -bot suffixed dir, then whichever has data_cache content
    for d in cands:
        if d.name == bot + "-bot":
            return d
    for d in cands:
        if (d / "data_cache" / "liveness.json").exists():
            return d
    return cands[0]


def push_directive(bot: str, directive: dict) -> Path:
    bot_dir = bot_data_dir(bot)
    # Authoritative brain channel — SEPARATE from agent_signal.json (which the
    # signal-broadcaster overwrites with EVOLVE_INSIGHT/EVOLVE_STATS broadcast
    # prose). poll_actions() reads brain_directive.json FIRST so a directive
    # we push is never stomped by the broadcaster before the bot applies it.
    sig_path = bot_dir / "data_cache" / "brain_directive.json"
    sig_path.parent.mkdir(parents=True, exist_ok=True)
    payload = directive.copy()
    payload["timestamp"] = datetime.now(timezone.utc).isoformat()
    payload["_source"] = "evolve-insight-to-action"
    sig_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return sig_path


def main():
    argv = sys.argv[1:]
    if len(argv) < 1:
        print(__doc__); sys.exit(1)
    bot = argv[0]
    payload = {}
    reason = "evolve insight"
    i = 1
    while i < len(argv):
        a = argv[i]
        if a == "--reason":
            reason = argv[i + 1]; i += 2
        elif a == "--risk-scale":
            payload["risk_scale"] = float(argv[i + 1]); i += 2
        elif a == "--symbols":
            payload["symbols"] = [x.strip() for x in argv[i + 1].split(",") if x.strip()]; i += 2
        elif a == "--strategy":
            payload["strategy"] = argv[i + 1]; i += 2
        elif a == "--pause":
            payload["trade"] = "pause"; i += 1
        elif a == "--resume":
            payload["trade"] = "on"; i += 1
        elif a == "--action":
            payload["action"] = argv[i + 1]; i += 2
        else:
            i += 1
    payload["reason"] = reason
    path = push_directive(bot, payload)
    print(json.dumps({"written": str(path), "payload": payload}, indent=2))


if __name__ == "__main__":
    main()
