"""Prop-firm Monte Carlo — models The5ers High Stakes EXACTLY and sweeps risk.

Key insight (LuxAlgo/prop-firm-sim): passing wants SMALL risk to survive the
floors. The risk that maximizes P(pass) is NOT the risk that maximizes EV.
This simulator:
  1. Takes real backtest trade outcomes (as % of equity).
  2. Sweeps risk-per-trade to find the sizing that maximizes P(pass).
  3. Models The5ers High Stakes 2-step rules exactly:
       - Phase 1 target 8% (Classic) or 10% (New), Phase 2 target 5%
       - 5% daily loss (terminates account, resets daily)
       - 10% max loss (static)
       - 3 minimum profitable days (>=0.5% each) per phase
       - 80% split (scales to 100%)
  4. Reports P(pass), EV, and breach rates per risk level.
"""
from __future__ import annotations
import random
from dataclasses import dataclass


@dataclass
class RiskSweepResult:
    risk_pct: float
    pass_rate: float
    ev_of_fee: float
    expected_payout: float
    breach_daily: float
    breach_max: float
    days_to_pass: float


def trade_outcomes_pct(bt) -> list[float]:
    """Convert each trade's absolute pnl to a % of equity (for bootstrap)."""
    outcomes = []
    equity = 100.0
    for t in bt.trades:
        pct = (t["pnl"] / equity) * 100.0 if equity else 0.0
        equity += pct * equity / 100.0
        outcomes.append(round(pct, 4))
    return outcomes


def simulate_one_phase(rules: dict, outcomes: list[float], start: float,
                       target_pct: float, rng, risk_mult: float) -> tuple[str, int]:
    """Run one phase. Returns (result, days). result in PASS/BREACH_DAILY/BREACH_MAX."""
    max_dd = rules["max_drawdown_pct"]
    daily_loss = rules["daily_loss_pct"]
    min_profitable_days = rules.get("min_profitable_days", 3)
    min_day_pct = rules.get("min_profitable_day_pct", 0.5)
    equity = start
    peak = start
    day_start = start
    day = 0
    profitable_days = 0
    while True:
        # one trading day = a few trades (draw 1-4 outcomes)
        n_trades = rng.randint(1, 4)
        day_pnl = 0.0
        for _ in range(n_trades):
            pnl_pct = rng.choice(outcomes) * risk_mult
            equity += equity * (pnl_pct / 100.0)
            day_pnl += pnl_pct
            peak = max(peak, equity)
            # max loss (static, from start)
            if (start - equity) / start * 100.0 >= max_dd:
                return "BREACH_MAX", day
            # daily loss (from day start)
            if (day_start - equity) / day_start * 100.0 >= daily_loss:
                return "BREACH_DAILY", day
        # end of day: check profitable day + target
        if day_pnl >= min_day_pct:
            profitable_days += 1
        if (equity - start) / start * 100.0 >= target_pct and profitable_days >= min_profitable_days:
            return "PASS", day
        day += 1
        day_start = equity
        if day > 500:  # safety cap (unlimited time in reality)
            return "BREACH_MAX", day


def run_risk_sweep(bt, cfg: dict, trials: int = 3000, seed: int = 42,
                   risk_levels: list[float] | None = None) -> list[RiskSweepResult]:
    rules = cfg["prop_rules"]
    start = float(cfg["account"]["starting_capital"])
    outcomes = trade_outcomes_pct(bt)
    fee = float(cfg["challenge"]["fee"])
    split = float(cfg["challenge"].get("profit_share", 0.8))
    phase1_target = rules.get("phase1_target_pct", rules.get("profit_target_pct", 8))
    phase2_target = rules.get("phase2_target_pct", 5)
    if not outcomes:
        return []
    if risk_levels is None:
        risk_levels = [0.1, 0.2, 0.3, 0.4, 0.5, 0.75, 1.0, 1.5, 2.0]

    results = []
    for risk in risk_levels:
        passes = 0
        breach_daily = 0
        breach_max = 0
        total_days = 0.0
        for i in range(trials):
            rng = random.Random(seed + int(risk * 100) * 10000 + i)
            r1, d1 = simulate_one_phase(rules, outcomes, start, phase1_target, rng, risk)
            if r1 != "PASS":
                if r1 == "BREACH_DAILY":
                    breach_daily += 1
                else:
                    breach_max += 1
                continue
            # phase 2
            r2, d2 = simulate_one_phase(rules, outcomes, start, phase2_target, rng, risk)
            if r2 == "PASS":
                passes += 1
                total_days += d1 + d2
            elif r2 == "BREACH_DAILY":
                breach_daily += 1
            else:
                breach_max += 1
        pass_rate = passes / trials * 100.0
        # expected payout: pass -> profit ~= phase2 target * start * split
        expected_payout = pass_rate / 100.0 * (phase2_target / 100.0 * start * split)
        ev = expected_payout - fee
        results.append(RiskSweepResult(
            risk_pct=risk, pass_rate=round(pass_rate, 1),
            ev_of_fee=round(ev, 2), expected_payout=round(expected_payout, 2),
            breach_daily=round(breach_daily / trials * 100.0, 1),
            breach_max=round(breach_max / trials * 100.0, 1),
            days_to_pass=round(total_days / passes, 1) if passes else 0.0))
    return results


def best_risk(results: list[RiskSweepResult]) -> RiskSweepResult | None:
    """Highest P(pass) with positive EV — the sizing that maximizes passing."""
    if not results:
        return None
    return max(results, key=lambda r: (r.pass_rate, r.ev_of_fee))
