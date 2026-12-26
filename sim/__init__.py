"""Monte Carlo prop-firm simulator — PASS PROBABILITY and EXPECTED VALUE of a
challenge BEFORE you pay the fee. Informed by LuxAlgo/prop-firm-sim (know your
odds first) and Makeph/prop-ev (most challenges are -EV by construction).

Approach:
  1. Backtest the strategy on real data -> trade outcomes as % of equity.
  2. Bootstrap-simulate the challenge thousands of times, applying the firm's
     exact rules (daily loss, max drawdown, profit target).
  3. Output P(pass), expected profit, EV of the fee, and breach rates.
"""
from __future__ import annotations
import random
from dataclasses import dataclass

from backtest import BacktestResult


@dataclass
class MonteCarloResult:
    trials: int
    pass_rate: float
    expected_return_pct: float
    expected_payout: float       # after profit split
    ev_of_fee: float             # expected payout minus challenge fee
    breach_rate_pct: float
    optimal_risk_pct: float


def trade_outcomes_pct(bt: BacktestResult) -> list[float]:
    """Convert each trade's absolute pnl to a % of equity (for bootstrap)."""
    outcomes = []
    equity = 100.0
    for t in bt.trades:
        pct = (t["pnl"] / equity) * 100.0 if equity else 0.0
        equity += pct * equity / 100.0
        outcomes.append(round(pct, 4))
    return outcomes


def simulate_one(rules: dict, outcomes: list[float], start: float, rng) -> str:
    """Run one challenge. Returns PASS or BREACH."""
    target = rules["profit_target_pct"]
    max_dd = rules["max_drawdown_pct"]
    daily_loss = rules["daily_loss_pct"]
    equity = start
    peak = start
    day_start = start
    day = 0
    while True:
        pnl_pct = rng.choice(outcomes)
        equity += equity * (pnl_pct / 100.0)
        peak = max(peak, equity)
        if (peak - equity) / peak * 100.0 >= max_dd:
            return "BREACH"
        if (day_start - equity) / day_start * 100.0 >= daily_loss:
            return "BREACH"
        if (equity - start) / start * 100.0 >= target:
            return "PASS"
        day += 1
        if day % 5 == 0:
            day_start = equity


def run_monte_carlo(bt: BacktestResult, cfg: dict, trials: int = 2000,
                    seed: int = 42) -> MonteCarloResult:
    rules = cfg["prop_rules"]
    start = float(cfg["account"]["starting_capital"])
    outcomes = trade_outcomes_pct(bt)
    fee = float(cfg["challenge"]["fee"])
    split = float(cfg["prop_rules"].get("profit_share", 0.8))
    if not outcomes:
        return MonteCarloResult(trials, 0.0, 0.0, 0.0, -fee, 0.0,
                                float(cfg["strategy"].get("risk_per_trade_pct", 0.5)))
    passes = 0
    for i in range(trials):
        rng = random.Random(seed + i)
        if simulate_one(rules, outcomes, start, rng) == "PASS":
            passes += 1
    pass_rate = passes / trials * 100.0
    target_amnt = start * (rules["profit_target_pct"] / 100.0)
    expected_payout = target_amnt * split * pass_rate / 100.0
    return MonteCarloResult(
        trials=trials, pass_rate=round(pass_rate, 1),
        expected_return_pct=round(rules["profit_target_pct"] * pass_rate / 100.0, 2),
        expected_payout=round(expected_payout, 2),
        ev_of_fee=round(expected_payout - fee, 2),
        breach_rate_pct=round(100.0 - pass_rate, 1),
        optimal_risk_pct=float(cfg["strategy"].get("risk_per_trade_pct", 0.5)),
    )