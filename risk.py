"""Risk management for the crypto futures prop-firm bot.

The prop-firm evaluation is a HARD constraint problem: hit the profit target
without breaching the daily-loss or max-drawdown limits. This module enforces
those rules and sizes positions so a single trade can never blow the account.
"""
from __future__ import annotations
import json
import time
from pathlib import Path
from dataclasses import dataclass, field


@dataclass
class PropState:
    starting_capital: float
    equity: float
    peak_equity: float
    day_start_equity: float
    day: str
    trades_today: int = 0
    daily_pnl: float = 0.0
    breached: bool = False
    breach_reason: str = ""


class PropRisk:
    """Enforces prop-firm rules and sizes positions by risk-per-trade."""

    def __init__(self, cfg: dict, state_path: str = "data_cache/prop_state.json"):
        self.cfg = cfg
        self.rules = cfg.get("prop_rules", {})
        self.leverage = float(cfg.get("account", {}).get("leverage", 10))
        self.risk_per_trade_pct = float(cfg.get("strategy", {}).get("risk_per_trade_pct", 0.5))
        self.state_path = Path(state_path)
        self.state = self._load_or_init()

    def _load_or_init(self) -> PropState:
        if self.state_path.exists():
            try:
                d = json.loads(self.state_path.read_text())
                return PropState(**d)
            except Exception:
                pass
        cap = float(self.cfg.get("account", {}).get("starting_capital", 10000))
        today = time.strftime("%Y-%m-%d")
        return PropState(starting_capital=cap, equity=cap, peak_equity=cap,
                         day_start_equity=cap, day=today)

    def _save(self):
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(self.state.__dict__, indent=2))

    def _roll_day(self):
        today = time.strftime("%Y-%m-%d")
        if today != self.state.day:
            self.state.day = today
            self.state.day_start_equity = self.state.equity
            self.state.daily_pnl = 0.0
            self.state.trades_today = 0

    def check_breach(self) -> str | None:
        """Return a breach reason if the account has breached prop rules."""
        self._roll_day()
        s = self.state
        # max drawdown from peak
        dd = (s.peak_equity - s.equity) / s.peak_equity * 100.0
        if dd >= float(self.rules.get("max_drawdown_pct", 10)):
            return f"max drawdown breached: {dd:.1f}% >= {self.rules['max_drawdown_pct']}%"
        # daily loss
        daily = (s.day_start_equity - s.equity) / s.day_start_equity * 100.0
        if daily >= float(self.rules.get("daily_loss_pct", 5)):
            return f"daily loss breached: {daily:.1f}% >= {self.rules['daily_loss_pct']}%"
        return None

    def can_trade(self) -> tuple[bool, str]:
        """Can we open a new trade right now?"""
        self._roll_day()
        s = self.state
        if s.breached:
            return False, s.breach_reason
        breach = self.check_breach()
        if breach:
            s.breached = True
            s.breach_reason = breach
            self._save()
            return False, breach
        if s.trades_today >= int(self.rules.get("max_daily_trades", 10)):
            return False, "daily trade cap reached"
        # profit target reached -> pass
        pnl_pct = (s.equity - s.starting_capital) / s.starting_capital * 100.0
        if pnl_pct >= float(self.rules.get("profit_target_pct", 8)):
            return False, f"PROFIT TARGET HIT: +{pnl_pct:.1f}% — evaluation passed"
        # profit-distribution guard (HyroTrader/CFT rule): no single day may count
        # for more than `max_day_share_pct` of the profit target. Prevents a
        # one-lucky-day pass that the firm would reject, and forces consistency.
        max_share = float(self.rules.get("max_day_share_pct", 40))
        target_usd = s.starting_capital * float(self.rules.get("profit_target_pct", 8)) / 100.0
        if target_usd > 0 and s.daily_pnl > 0:
            day_share = s.daily_pnl / target_usd * 100.0
            if day_share > max_share:
                return False, (f"profit-distribution guard: today {day_share:.0f}% "
                                f"of target > {max_share:.0f}% cap — stop for the day")
        return True, "ok"

    def position_size(self, price: float, stop_distance: float) -> float:
        """Size a position so the stop loss risks `risk_per_trade_pct` of equity.
        Returns contract qty. stop_distance is in price units (e.g. 2x ATR)."""
        s = self.state
        risk_usd = s.equity * (self.risk_per_trade_pct / 100.0)
        if stop_distance <= 0 or price <= 0:
            return 0.0
        qty = risk_usd / stop_distance
        # cap by leverage: notional (qty*price) <= equity * leverage
        max_qty = (s.equity * self.leverage) / price
        return min(qty, max_qty)

    def on_trade_result(self, pnl: float):
        """Update state after a trade closes."""
        self._roll_day()
        s = self.state
        s.equity += pnl
        s.daily_pnl += pnl
        s.trades_today += 1
        if s.equity > s.peak_equity:
            s.peak_equity = s.equity
        self._save()
