"""Tests for the crypto futures prop-firm bot (modular architecture)."""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import yaml

from data import Indicators, Candle
from strategy import TrendStrategy
from risk import RiskEngine
from execution import PaperBroker
from backtest import BacktestResult
from sim import run_monte_carlo


def _cfg():
    with open(os.path.join(os.path.dirname(__file__), "config.yaml")) as f:
        return yaml.safe_load(f)


def _candles(closes):
    return [Candle(ts=i, open=c, high=c + 1, low=c - 1, close=c, volume=100) for i, c in enumerate(closes)]


def test_indicators():
    assert Indicators.ema([1, 2, 3, 4, 5], 3) > 0
    assert 0 <= Indicators.rsi([1, 2, 3, 4, 5], 14) <= 100


def test_strategy_trend_direction():
    s = TrendStrategy(_cfg())
    up = _candles([100 + i for i in range(60)])
    sig = s.evaluate(up)
    assert sig is not None and sig.action == "LONG", sig
    down = _candles([200 - i for i in range(60)])
    sig2 = s.evaluate(down)
    assert sig2 is not None and sig2.action == "SHORT", sig2


def test_risk_blocks_breach(tmp_path):
    r = RiskEngine(_cfg(), state_path=str(tmp_path / "p.json"))
    r.state.peak_equity = 10000
    r.state.equity = 8800  # 12% drawdown
    can, reason = r.status()
    assert not can and "drawdown" in reason.lower()


def test_risk_sizing_respects_leverage(tmp_path):
    r = RiskEngine(_cfg(), state_path=str(tmp_path / "p.json"))
    qty = r.size(100.0, 98.0)  # stop_dist 2
    assert qty * 100.0 <= 10000 * r.leverage


def test_paper_broker_settles(tmp_path):
    b = PaperBroker(_cfg(), state_path=str(tmp_path / "t.json"))
    from strategy import Signal
    sig = Signal("LONG", 100.0, 98.0, 104.0, "test")
    t = b.open(sig, 1.0)
    assert t is not None
    closed = b.settle(105.0, 104.0)  # high hits target
    assert len(closed) == 1 and closed[0].status == "WON"


def test_monte_carlo_runs():
    bt = BacktestResult(trades=[{"pnl": 50, "status": "WON"}, {"pnl": -20, "status": "LOST"}],
                        win_rate=50.0, num_trades=2, total_pnl=30.0,
                        max_drawdown_pct=1.0, avg_win=50.0, avg_loss=-20.0, profit_factor=2.5)
    mc = run_monte_carlo(bt, _cfg(), trials=100)
    assert 0 <= mc.pass_rate <= 100
    assert mc.ev_of_fee is not None