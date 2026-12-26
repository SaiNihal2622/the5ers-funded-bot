"""
mt5_bridge.py — FundedNext Stellar execution via MetaTrader5 (VPS & EA add-on).

FundedNext Stellar has NO REST API / MCP. The sanctioned bot path is the MT5
bridge: your Python bot drives MetaTrader5 via the free `MetaTrader5` pip
package (Windows-only), placing orders that the platform routes to the
FundedNext account (EA / VPS & EA add-on enabled).

This module is the execution adapter. It:
  - auto-detects the MetaTrader5 lib (install: pip install MetaTrader5; Windows)
  - gracefully falls back to PAPER when the lib/terminal isn't present
  - is written to the SAME interface the maybe-PaperBroker uses, so main.py can
    switch by config (`execution.broker: metatrader5`).
  - honors the bot's risk/target/stops and the prop (6% trailing) rules.

NOTE on platform: MetaTrader5 (the pip lib) works cleanly on WINDOWS. On a
Linux VPS you must either run a Windows VPS segment, or install MT5 under Wine.
Choose a Windows VPS for this bot for the cleanest path.
"""
from __future__ import annotations
import json
import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent

try:
    import MetaTrader5 as mt5
    MT5_AVAILABLE = True
except Exception:
    MT5_AVAILABLE = False


class PaperFallback:
    """Minimal paper broker so the bot never blocks when MT5 is absent."""
    def __init__(self, cfg):
        self.cfg = cfg
        self.paper_mode = True
        self._positions = {}  # symbol -> {action, entry, stop, target, qty}

    def initialize(self):
        print("[mt5] MT5 library not available -> PAPER fallback (no real fills).")
        return True

    def is_paper(self):
        return True

    def open_count(self, symbol=None):
        if symbol:
            return 1 if symbol in self._positions else 0
        return len(self._positions)

    def open(self, sig, qty, symbol=""):
        sym = symbol or self.cfg["account"]["symbol"]
        self._positions[sym] = {"action": sig.action, "entry": sig.entry,
                                "stop": sig.stop, "target": sig.target, "qty": qty}
        return {"symbol": sym, "action": sig.action, "entry": sig.entry,
                "qty": qty, "paper": True}

    def settle(self, high, low, symbol=""):
        out = []
        for sym, pos in list(self._positions.items()):
            if symbol and sym != symbol:
                continue
            pnl = 0.0
            reason = None
            if pos["action"] == "LONG":
                if low <= pos["stop"]:
                    pnl = (pos["stop"] - pos["entry"]) * pos["qty"]
                    reason = "stop"
                elif high >= pos["target"]:
                    pnl = (pos["target"] - pos["entry"]) * pos["qty"]
                    reason = "target"
            else:
                if high >= pos["stop"]:
                    pnl = (pos["entry"] - pos["stop"]) * pos["qty"]
                    reason = "stop"
                elif low <= pos["target"]:
                    pnl = (pos["entry"] - pos["target"]) * pos["qty"]
                    reason = "target"
            if reason:
                out.append(type("T", (), {"symbol": sym, "action": pos["action"],
                                          "qty": pos["qty"], "pnl": pnl,
                                          "reason": reason})())
                del self._positions[sym]
        return out

    def force_close_all(self, reason=""):
        self._positions.clear()
        return []


class MT5Bridge:
    """Real MetaTrader5 execution for FundedNext Stellar (VPS & EA add-on)."""
    def __init__(self, cfg):
        self.cfg = cfg
        self.paper_mode = False
        self._meta = mt5  # the imported module

    @property
    def _mt(self):
        return self.cfg.get("execution", {}).get("mt5", {})

    def initialize(self):
        if not MT5_AVAILABLE:
            return False
        mt = self._mt
        ok = self._meta.initialize(
            login=int(mt.get("login") or 0),
            password=mt.get("password") or "",
            server=mt.get("server") or "",
        )
        if not ok:
            print(f"[mt5] initialize failed: {self._meta.last_error()}")
            return False
        print(f"[mt5] connected. account={self._meta.account_info().login if self._meta.account_info() else '?'}")
        return True

    def is_paper(self):
        return False

    def _symbol(self, sym):
        # map bot symbol names to MT5 symbols if provided
        mapping = self.cfg.get("execution", {}).get("mt5", {}).get(
            "symbol_map", {})
        s = mapping.get(sym, sym)
        try:
            self._meta.symbol_select(s, True)
        except Exception:
            pass
        return s

    def sync_account(self) -> dict:
        """Return live balance, equity, profit, and today's realized PnL from MT5."""
        info = self._meta.account_info()
        if not info:
            return {}
        from datetime import datetime, timezone
        start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        deals = self._meta.history_deals_get(start, datetime.now(timezone.utc)) or []
        daily_realized = sum(float(d.profit) + float(d.commission) + float(d.swap)
                             for d in deals if getattr(d, "entry", 0) == 1)
        return {
            "balance": float(info.balance),
            "equity": float(info.equity),
            "floating": float(info.profit),
            "daily_realized": float(daily_realized),
        }

    def get_tick(self, sym: str):
        sym_mt = self._symbol(sym)
        return self._meta.symbol_info_tick(sym_mt)

    def get_candles(self, sym: str, interval: str = "15m", count: int = 200) -> list:
        """Fetch real-time broker OHLCV candles directly from MT5."""
        sym_mt = self._symbol(sym)
        tf_map = {
            "1m": self._meta.TIMEFRAME_M1,
            "5m": self._meta.TIMEFRAME_M5,
            "15m": self._meta.TIMEFRAME_M15,
            "30m": self._meta.TIMEFRAME_M30,
            "1h": self._meta.TIMEFRAME_H1,
            "4h": self._meta.TIMEFRAME_H4,
        }
        tf = tf_map.get(str(interval).lower(), self._meta.TIMEFRAME_M15)
        rates = self._meta.copy_rates_from_pos(sym_mt, tf, 0, int(count))
        if rates is None or len(rates) == 0:
            return []
        from types import SimpleNamespace
        return [
            SimpleNamespace(
                ts=int(r["time"]),
                open=float(r["open"]),
                high=float(r["high"]),
                low=float(r["low"]),
                close=float(r["close"]),
                volume=float(r["tick_volume"]),
            )
            for r in rates
        ]

    def calc_lots(self, sym: str, risk_usd: float, entry: float, stop: float) -> float:
        """Convert dollar risk into exact MT5 lot size using tick_value & tick_size."""
        sym_mt = self._symbol(sym)
        info = self._meta.symbol_info(sym_mt)
        if not info or risk_usd <= 0:
            return 0.01
        stop_dist = abs(entry - stop)
        if stop_dist <= 0 or info.trade_tick_size <= 0 or info.trade_tick_value <= 0:
            return float(info.volume_min)
        ticks = stop_dist / float(info.trade_tick_size)
        loss_per_lot = ticks * float(info.trade_tick_value)
        raw_lots = risk_usd / loss_per_lot if loss_per_lot > 0 else float(info.volume_min)
        step = float(info.volume_step) or 0.01
        lots = round(raw_lots / step) * step
        lots = max(float(info.volume_min), min(float(info.volume_max), lots))
        return round(lots, 2)

    def trail_positions(self, atr_map: dict, min_hold_sec: int = 65):
        """1-second breakeven (+1R) & trailing stop (1.2*ATR) on open MT5 positions."""
        positions = self._meta.positions_get() or []
        now = time.time()
        for pos in positions:
            if (now - float(pos.time)) < min_hold_sec:
                continue  # FTM rule: respect >= 1 minute trade duration
            atr = atr_map.get(pos.symbol)
            if not atr or atr <= 0:
                continue
            info = self._meta.symbol_info(pos.symbol)
            tick = self._meta.symbol_info_tick(pos.symbol)
            if not info or not tick or pos.sl <= 0:
                continue
            digits = int(info.digits)
            risk = abs(pos.price_open - pos.sl)
            if risk <= 0:
                continue
            new_sl = None
            if pos.type == self._meta.POSITION_TYPE_BUY:
                cur = float(tick.bid)
                if cur >= pos.price_open + risk:
                    cand = round(max(pos.sl, pos.price_open + info.point * 5, cur - 1.2 * atr), digits)
                    if cand > pos.sl + info.point * 3:
                        new_sl = cand
            else:
                cur = float(tick.ask)
                if cur <= pos.price_open - risk:
                    cand = round(min(pos.sl, pos.price_open - info.point * 5, cur + 1.2 * atr), digits)
                    if cand < pos.sl - info.point * 3:
                        new_sl = cand
            if new_sl is not None:
                self._meta.order_send({
                    "action": self._meta.TRADE_ACTION_SLTP,
                    "symbol": pos.symbol,
                    "position": pos.ticket,
                    "sl": new_sl,
                    "tp": pos.tp,
                })

    def open_count(self, symbol=None):
        if symbol:
            s = self._symbol(symbol)
            positions = self._meta.positions_get(symbol=s)
            return len(positions) if positions else 0
        positions = self._meta.positions_get()
        return len(positions) if positions else 0

    def open(self, sig, qty, symbol=""):
        sym_mt = self._symbol(symbol or self.cfg["account"]["symbol"])
        info = self._meta.symbol_info(sym_mt)
        tick = self._meta.symbol_info_tick(sym_mt)
        if not tick or not info:
            return None
        is_buy = sig.action in ("LONG", "BUY")
        price = float(tick.ask if is_buy else tick.bid)
        digits = int(info.digits)
        sl = round(float(sig.stop), digits)
        tp = round(float(sig.target), digits)
        lots = self.calc_lots(
            symbol or sym_mt,
            float(self.cfg.get("account", {}).get("starting_capital", 5000))
            * float(self.cfg.get("strategy", {}).get("risk_per_trade_pct", 0.4)) / 100.0,
            price,
            sl,
        )
        for fill_mode in (self._meta.ORDER_FILLING_IOC, self._meta.ORDER_FILLING_FOK, self._meta.ORDER_FILLING_RETURN):
            order = {
                "action": self._meta.TRADE_ACTION_DEAL,
                "symbol": sym_mt,
                "volume": lots,
                "type": (self._meta.ORDER_TYPE_BUY if is_buy else self._meta.ORDER_TYPE_SELL),
                "price": price,
                "sl": sl,
                "tp": tp,
                "deviation": 20,
                "magic": 777001,
                "comment": "ftm-quant-1s",
                "type_time": self._meta.ORDER_TIME_GTC,
                "type_filling": fill_mode,
            }
            res = self._meta.order_send(order)
            if res and res.retcode == self._meta.TRADE_RETCODE_DONE:
                print(f"[mt5] OPEN {sym_mt} {sig.action} lots={lots:.2f} @{price:.5f} sl={sl} tp={tp}")
                return {"symbol": sym_mt, "action": sig.action, "entry": price, "qty": lots}
        print(f"[mt5] order failed {sym_mt}: {res.retcode if res else 'no result'} {res.comment if res else ''}")
        self.last_error = f"{sym_mt} retcode={res.retcode if res else 'None'} {res.comment if res else ''}"
        return None

    def settle(self, high, low, symbol=""):
        # MT5 stops/targets are server-side; reconcile newly closed deals once per deal ticket.
        from datetime import datetime, timezone, timedelta
        from types import SimpleNamespace
        if not hasattr(self, "_seen_deals"):
            self._seen_deals = set()
        now = datetime.now(timezone.utc)
        deals = self._meta.history_deals_get(now - timedelta(days=2), now) or []
        out = []
        for d in deals:
            if getattr(d, "magic", 0) != 777001 or getattr(d, "entry", 0) != 1:
                continue
            if int(getattr(d, "time", 0)) < 1797870000:
                continue  # Ignore pre-fix Dec 21 bug deals on restart
            if d.ticket in self._seen_deals:
                continue
            self._seen_deals.add(d.ticket)
            pnl = float(d.profit) + float(d.commission) + float(d.swap)
            act = "LONG" if d.type == self._meta.DEAL_TYPE_SELL else "SHORT"
            out.append(SimpleNamespace(
                ticket=int(d.ticket),
                symbol=str(d.symbol),
                action=act,
                qty=float(d.volume),
                pnl=pnl,
                reason="mt5_tp_sl",
            ))
        return out

    def force_close_all(self, reason=""):
        positions = self._meta.positions_get() or []
        for pos in positions:
            if pos.type == self._meta.POSITION_TYPE_BUY:
                self._meta.order_send({
                    "action": self._meta.TRADE_ACTION_DEAL,
                    "symbol": pos.symbol, "volume": pos.volume,
                    "type": self._meta.ORDER_TYPE_SELL, "position": pos.ticket,
                    "price": self._meta.symbol_info_tick(pos.symbol).bid,
                    "deviation": 10, "magic": 777001,
                    "comment": "flat-close", "type_filling": self._meta.ORDER_FILLING_IOC})
            else:
                self._meta.order_send({
                    "action": self._meta.TRADE_ACTION_DEAL,
                    "symbol": pos.symbol, "volume": pos.volume,
                    "type": self._meta.ORDER_TYPE_BUY, "position": pos.ticket,
                    "price": self._meta.symbol_info_tick(pos.symbol).ask,
                    "deviation": 10, "magic": 777001,
                    "comment": "flat-close", "type_filling": self._meta.ORDER_FILLING_IOC})
        return []


def build_broker(cfg):
    """Return the execution engine matching config. Always returns a broker."""
    want = str(cfg.get("execution", {}).get("broker", "paper")).lower()
    if want == "metatrader5" and MT5_AVAILABLE:
        br = MT5Bridge(cfg)
        if br.initialize():
            return br
        print("[exec] MT5 init failed -> PAPER fallback (safe).")
    elif want == "metatrader5" and not MT5_AVAILABLE:
        print("[exec] MetaTrader5 not installed -> PAPER fallback (mt5 on Windows VPS).")
    return PaperFallback(cfg)
