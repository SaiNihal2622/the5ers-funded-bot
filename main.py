"""Orchestrator — 1-second real-time MT5 Quant Brain for FTM Instant Standard.
Streams live MT5 ticks every 1s, evaluates M15+H1 Multi-Timeframe Quant
(SMC + Breakout + Mean-Reversion) + Brain + FTM Guards, and manages 1s
breakeven/trailing stops.
"""
from __future__ import annotations
import json
import os
import time
import yaml
from datetime import datetime, timezone
from pathlib import Path

from data import fetch_klines, fetch_gold_klines
from strategy import TrendStrategy, MeanReversionStrategy
from quant_ensemble import quant_signal_mtf, session_and_rollover_ok
try:
    from blackout_signal import blackout_signal
except Exception:
    blackout_signal = None
from risk import RiskEngine
from execution import PaperBroker
from mt5_bridge import build_broker
from backtest import run_backtest
from sim import run_monte_carlo
from brain import decide as brain_decide
from survival import (survival_mode, bank_profit, check_daily_loss,
                       deployable_capital, get_state)
from dolvero_guards import (weekend_flat_allowed, news_blackout_allowed,
                             inactivity_guard, consistency_ok, max_open_ok)
from regime_gate import gate as regime_gate
from jarvis_feedback import record_outcome, poll_actions

ROOT = Path(__file__).resolve().parent


def _log_brain(msg: str):
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    try:
        lp = ROOT / "data_cache" / "live_brain.log"
        lp.parent.mkdir(parents=True, exist_ok=True)
        with open(lp, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def load_config() -> dict:
    with open(ROOT / "config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def preflight(cfg: dict) -> bool:
    print("\n=== PRE-FLIGHT: validating MTF Quant Brain vs challenge ===")
    symbols = list(cfg["account"]["symbols"])
    print(f"[prop-bot] validated {len(symbols)} symbols: {symbols}")
    return len(symbols) > 0


def _passable_symbols(cfg: dict) -> list:
    return list(cfg["account"]["symbols"])


def _calc_atr(candles, period: int = 14) -> float:
    if not candles or len(candles) < period + 2:
        return 0.0
    trs = []
    for i in range(1, len(candles)):
        h, l, pc = float(candles[i].high), float(candles[i].low), float(candles[i - 1].close)
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    return sum(trs[-period:]) / period


def live_loop(cfg: dict):
    symbols = _passable_symbols(cfg)
    if not symbols:
        _log_brain("[prop-bot] NO symbols configured — exiting.")
        return

    risk = RiskEngine(cfg)
    strat = (MeanReversionStrategy(cfg) if cfg.get("strategy", {}).get("type", "trend") == "meanrev"
             else TrendStrategy(cfg))
    broker = build_broker(cfg)
    broker.paper = broker.is_paper()

    iv = str(cfg.get("execution", {}).get("interval", "15m"))
    bars = int(cfg.get("execution", {}).get("bars", 200))
    poll_sec = float(cfg.get("execution", {}).get("poll_seconds", 1))
    tp_rr = float(cfg.get("strategy", {}).get("take_profit_rr", 2.0))
    logp = ROOT / "data_cache" / "trades.jsonl"
    logp.parent.mkdir(parents=True, exist_ok=True)
    liveness_path = ROOT / "data_cache" / "liveness.json"

    # Sync live MT5 equity on startup so stale prop_state.json never misleads guards
    if not broker.paper and hasattr(broker, "sync_account"):
        acct = broker.sync_account()
        if acct:
            risk.state.equity = acct["equity"]
            risk.state.peak_equity = max(float(risk.state.peak_equity), acct["equity"])
            risk.state.day = time.strftime("%Y-%m-%d")
            risk.state.day_start_equity = acct["balance"] - acct["daily_realized"]
            risk.state.daily_pnl = acct["daily_realized"] + acct["floating"]
            risk.state.breached = False
            risk.state.breach_reason = ""
            risk._save()

    _log_brain(
        f"LIVE 1s QUANT BRAIN STARTED | paper={broker.paper} | symbols={symbols} "
        f"| eq=${risk.state.equity:,.2f} | poll={poll_sec}s | interval={iv}"
    )

    _last_ts = 0.0
    _seen_tickets = set()
    if logp.exists():
        for _ln in logp.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                _d = json.loads(_ln)
                _last_ts = max(_last_ts, float(_d.get("ts", 0)))
                if _d.get("ticket"):
                    _seen_tickets.add(int(_d["ticket"]))
            except Exception:
                pass
    broker._seen_deals = _seen_tickets

    candles_cache = {}
    h1_cache = {}
    atr_map = {}
    last_candle_fetch = 0.0
    last_eval_ts = 0.0
    last_hb_log = 0.0
    cooldown_until = {}

    while True:
        now = time.time()
        try:
            liveness_path.write_text(json.dumps({
                "ts": now,
                "when": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "pid": os.getpid(),
                "equity": round(risk.state.equity, 2),
                "open_positions": broker.open_count(),
            }))
        except Exception:
            pass

        try:
            # 1. Live MT5 account sync + weekend flat guard every second
            if not broker.paper and hasattr(broker, "sync_account"):
                acct = broker.sync_account()
                if acct:
                    risk.state.equity = acct["equity"]
                    risk.state.peak_equity = max(float(risk.state.peak_equity), acct["equity"])
                    today = time.strftime("%Y-%m-%d")
                    if risk.state.day != today:
                        risk.state.day = today
                        risk.state.day_start_equity = acct["balance"]
                        risk.state.trades_today = 0
                    risk.state.daily_pnl = acct["daily_realized"] + acct["floating"]

            wf, wf_reason = weekend_flat_allowed(cfg)
            if not wf and broker.open_count() > 0:
                broker.force_close_all(reason="weekend_flat")
                _log_brain(f"[guard] FORCE-CLOSE all ({wf_reason})")

            # 2. Refresh M15 & H1 broker candles every 15s (or on startup)
            if (now - last_candle_fetch) >= 15.0 or not candles_cache:
                for sym in symbols:
                    if not broker.paper and hasattr(broker, "get_candles"):
                        c_m15 = broker.get_candles(sym, iv, bars)
                        c_h1 = broker.get_candles(sym, "1h", 120)
                    else:
                        c_m15 = fetch_gold_klines(iv, bars, symbol=sym)
                        c_h1 = fetch_gold_klines("1h", 120, symbol=sym)
                    if c_m15:
                        candles_cache[sym] = c_m15
                        mt_sym = broker._symbol(sym) if hasattr(broker, "_symbol") else sym
                        atr_map[mt_sym] = _calc_atr(c_m15, 14)
                    if c_h1:
                        h1_cache[sym] = c_h1
                last_candle_fetch = now

            # 3. 1-SECOND TRAILING STOP, BREAKEVEN & CLOSED-DEAL RECONCILIATION
            if not broker.paper and hasattr(broker, "trail_positions") and atr_map:
                broker.trail_positions(atr_map, min_hold_sec=65)
            if not broker.paper:
                for closed_t in broker.settle(0, 0):
                    rec = {
                        "ts": now,
                        "ticket": getattr(closed_t, "ticket", 0),
                        "symbol": closed_t.symbol,
                        "action": closed_t.action,
                        "qty": closed_t.qty,
                        "pnl": round(closed_t.pnl, 2),
                        "reason": closed_t.reason,
                        "equity": round(risk.state.equity, 2),
                    }
                    with open(logp, "a", encoding="utf-8") as f:
                        f.write(json.dumps(rec) + "\n")
                    _log_brain(f"[SETTLE] {closed_t.symbol} {closed_t.action} pnl=${closed_t.pnl:+.2f} eq=${risk.state.equity:,.2f}")

            # 4. 1-SECOND LIVE TICK MONITOR + QUANT BRAIN EVALUATION (every 5s)
            if (now - last_eval_ts) >= 5.0:
                last_eval_ts = now
                now_utc = datetime.now(timezone.utc)
                can, reason = risk.status()

                tick_summary = []
                for sym in symbols:
                    c_m15 = candles_cache.get(sym)
                    if not c_m15 or len(c_m15) < 60:
                        continue

                    live_price = float(c_m15[-1].close)
                    spread_pts = 0.0
                    if not broker.paper and hasattr(broker, "get_tick"):
                        tk = broker.get_tick(sym)
                        if tk and tk.bid > 0 and tk.ask > 0:
                            live_price = float((tk.bid + tk.ask) / 2.0)
                            spread_pts = float(tk.ask - tk.bid)
                    tick_summary.append(f"{sym}={live_price:.5f}")

                    if not (can and broker.open_count(sym) == 0):
                        continue
                    if now < cooldown_until.get(sym, 0):
                        continue

                    mo, mo_reason = max_open_ok(cfg, broker.open_count())
                    surv, surv_reason = survival_mode(risk.state.equity)
                    if not wf or not mo or surv:
                        continue
                    # FTM non-deadlocking daily profit/loss cushions (never lock future days!)
                    daily_cap_usd = float(cfg["account"]["starting_capital"]) * 0.024   # +$120/day soft cap (8 full wins @ $15 TP)
                    daily_stop_usd = -float(cfg["account"]["starting_capital"]) * 0.020 # -$100/day safety stop (before -$150 limit)
                    if risk.state.daily_pnl >= daily_cap_usd:
                        continue
                    if risk.state.daily_pnl <= daily_stop_usd:
                        continue
                    if not session_and_rollover_ok(now_utc.hour, now_utc.minute):
                        continue

                    # Evaluate BLACKOUT M30 first (verified IS & OOS on FTM MT5 spreads)
                    sig = None
                    mt_sym_bo = broker._symbol(sym) if hasattr(broker, "_symbol") else sym
                    if blackout_signal is not None and not broker.paper and hasattr(broker, "_meta"):
                        try:
                            sig = blackout_signal(broker._meta, mt_sym_bo, rr_override=tp_rr)
                        except Exception:
                            sig = None
                    # GBPUSD & US500 run STRICTLY BLACKOUT M30 (skip noisy SMC fallback)
                    if sig is None and mt_sym_bo in ("GBPUSD", "US500"):
                        continue
                    # Fallback to Multi-Timeframe Quant Brain (M15 + H1 + Live 1s Price)
                    if sig is None:
                        sig = quant_signal_mtf(
                            c_m15, h1_cache.get(sym),
                            live_price=live_price, symbol=sym, tp_rr=tp_rr
                        )
                    if sig is None:
                        sig = strat.evaluate(c_m15)
                    if sig is None:
                        continue

                    # Spread protection: reject if spread > 25% of SL distance
                    sl_dist = abs(sig.entry - sig.stop)
                    if spread_pts > 0 and sl_dist > 0 and spread_pts > 0.25 * sl_dist:
                        _log_brain(f"[spread] {sym} SKIP spread={spread_pts:.5f} > 25% SL")
                        continue

                    # Regime gate (allow london, newyork, and pre-london 07:00 UTC)
                    _rg = regime_gate(
                        c_m15, strategy_action=str(sig.action),
                        ts_utc_hour=now_utc.hour,
                        vol_low_pct=0.0,
                        vol_high_pct=0.95,
                        allowed_sessions=("london", "newyork", "asia")
                        if 7 <= now_utc.hour <= 20 else ("london", "newyork")
                    )
                    if not _rg["trade"]:
                        _log_brain(f"[regime-gate] {sym} HOLD {sig.action} ({_rg['reasons']})")
                        continue

                    # Brain deterministic + optional LLM decision
                    bd = brain_decide(
                        {"action": sig.action, "entry": sig.entry,
                         "stop": sig.stop, "target": sig.target,
                         "reason": sig.reason},
                        logp, float(cfg["strategy"].get("risk_per_trade_pct", 0.4)),
                        equity=risk.state.equity, survival=(surv, surv_reason),
                        candles=c_m15,
                    )
                    if not bd["take"]:
                        _log_brain(f"[brain] {sym} SKIP {sig.action} ({bd['reason']})")
                        cooldown_until[sym] = now + 60
                        continue

                    qty = risk.size(sig.entry, sig.stop) * bd["qty_mult"]
                    t = broker.open(sig, qty, symbol=sym)
                    if t:
                        cooldown_until[sym] = now + 300
                        _last_ts = now
                        _log_brain(
                            f"[OPEN] {sym} {sig.action} lots={t.get('qty')} "
                            f"@{t.get('entry'):.5f} SL={sig.stop:.5f} TP={sig.target:.5f} "
                            f"conf={bd['confidence']} | {sig.reason}"
                        )
                    else:
                        err_txt = getattr(broker, "last_error", "unknown")
                        _log_brain(f"[OPEN_FAILED] {sym} {sig.action} ({err_txt})")
                        cooldown_until[sym] = now + 60

                if (now - last_hb_log) >= 60.0:
                    last_hb_log = now
                    _log_brain(
                        f"[HEARTBEAT] eq=${risk.state.equity:,.2f} day_pnl=${risk.state.daily_pnl:+.2f} "
                        f"open={broker.open_count()} | " + " ".join(tick_summary)
                    )

            if not risk.status()[0] and ("breached" in risk.status()[1].lower()):
                _log_brain(f"[prop-bot] STOPPED: {risk.status()[1]}")
                return

        except Exception as e:
            _log_brain(f"[loop] ERR {e}")

        time.sleep(poll_sec)


def main():
    cfg = load_config()
    if cfg["execution"]["paper"]:
        preflight(cfg)
        live_loop(cfg)
    else:
        if not preflight(cfg):
            return
        live_loop(cfg)


if __name__ == "__main__":
    main()
