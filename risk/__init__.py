"""Risk layer — prop-firm rules, position sizing, and a breach guard.

The prop-firm evaluation is a HARD constraint problem: hit the profit target
without breaching the daily-loss or max-drawdown limits. This engine enforces
those rules and sizes every position so a single trade can never blow the
account. Mirrors the options bot's risk service.
"""
from __future__ import annotations
import json
import time
from pathlib import Path
from dataclasses import dataclass, asdict


@dataclass
class PropState:
    starting_capital: float
    equity: float
    peak_equity: float
    day: str
    day_start_equity: float
    trades_today: int = 0
    daily_pnl: float = 0.0
    breached: bool = False
    breach_reason: str = ""
    passed: bool = False


class RiskEngine:
    def __init__(self, cfg: dict, state_path: str = "data_cache/prop_state.json"):
        self.cfg = cfg
        self.rules = cfg["prop_rules"]
        self.leverage = float(cfg["account"].get("leverage", 10))
        self.risk_per_trade_pct = float(cfg["strategy"].get("risk_per_trade_pct", 0.5))
        self.state_path = Path(state_path)
        self.state = self._load_or_init()

    def _load_or_init(self) -> PropState:
        if self.state_path.exists():
            try:
                d = json.loads(self.state_path.read_text())
                return PropState(**{k: d[k] for k in PropState.__dataclass_fields__ if k in d})
            except Exception:
                pass
        cap = float(self.cfg["account"].get("starting_capital", 10000))
        today = time.strftime("%Y-%m-%d")
        return PropState(starting_capital=cap, equity=cap, peak_equity=cap,
                         day=today, day_start_equity=cap)

    def _save(self):
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(asdict(self.state), indent=2))

    def _roll_day(self):
        today = time.strftime("%Y-%m-%d")
        if today != self.state.day:
            self.state.day = today
            self.state.day_start_equity = self.state.equity
            self.state.daily_pnl = 0.0
            self.state.trades_today = 0

    def drawdown_pct(self) -> float:
        return (self.state.peak_equity - self.state.equity) / self.state.peak_equity * 100.0

    def daily_loss_pct(self) -> float:
        return (self.state.day_start_equity - self.state.equity) / self.state.day_start_equity * 100.0

    def pnl_pct(self) -> float:
        return (self.state.equity - self.state.starting_capital) / self.state.starting_capital * 100.0

    def status(self) -> tuple[bool, str]:
        """(can_trade, reason). Checks all prop rules. Returns the breach/pass
        reason so the caller can halt."""
        self._roll_day()
        if self.state.breached:
            return False, self.state.breach_reason
        if self.state.passed:
            return False, "PASSED — evaluation complete"
        if self.drawdown_pct() >= self.rules["max_drawdown_pct"]:
            self.state.breached = True
            self.state.breach_reason = f"max drawdown {self.drawdown_pct():.1f}% breached"
            self._save()
            return False, self.state.breach_reason
        if self.daily_loss_pct() >= self.rules["daily_loss_pct"]:
            self.state.breached = True
            self.state.breach_reason = f"daily loss {self.daily_loss_pct():.1f}% breached"
            self._save()
            return False, self.state.breach_reason
        # profit target: only applies when > 0. A no-target account (Dolvero
        # Instant, profit_target_pct=0) must NOT pass at any profit — it just
        # grinds qualifying days. Treat 0 as "no target".
        target = float(self.rules.get("profit_target_pct", 0.0))
        if target > 0 and self.pnl_pct() >= target:
            self.state.passed = True
            self._save()
            return False, f"PROFIT TARGET HIT +{self.pnl_pct():.1f}% — passed"
        if self.state.trades_today >= self.rules.get("max_daily_trades", 10):
            return False, "daily trade cap"
        return True, "ok"

    def size(self, entry: float, stop: float) -> float:
        """Size so a stop-loss risks `risk_per_trade_pct` of equity, capped by
        leverage (notional <= equity * leverage). Returns contract qty."""
        stop_dist = abs(entry - stop)
        if stop_dist <= 0 or entry <= 0:
            return 0.0
        risk_usd = self.state.equity * (self.risk_per_trade_pct / 100.0)
        qty = risk_usd / stop_dist
        max_qty = (self.state.equity * self.leverage) / entry
        return min(qty, max_qty)

    def on_result(self, pnl: float):
        self._roll_day()
        self.state.equity += pnl
        self.state.daily_pnl += pnl
        self.state.trades_today += 1
        if self.state.equity > self.state.peak_equity:
            self.state.peak_equity = self.state.equity
        self._save()