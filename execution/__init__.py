"""Execution layer — paper fills, order/Trade tracking, P&L. Multi-symbol."""
from __future__ import annotations
import time
import json
from pathlib import Path
from dataclasses import dataclass, asdict


@dataclass
class Trade:
    id: str
    symbol: str
    action: str
    entry: float
    stop: float
    target: float
    qty: float
    opened_at: float
    status: str = "OPEN"
    pnl: float = 0.0
    closed_at: float = 0.0
    reason: str = ""


class PaperBroker:
    """Simulates a futures exchange. Fills at the signal price, settles at stop
    (loss) or target (win) on the bar's intra-bar high/low (stop first if both
    hit — conservative). Tracks trades per symbol."""

    def __init__(self, cfg: dict, state_path: str = "data_cache/open_trades.json"):
        self.slippage_bps = float(cfg["execution"].get("slippage_bps", 10))
        self._open: dict[str, Trade] = {}
        self._path = Path(state_path)
        self._load()

    def _load(self):
        if self._path.exists():
            try:
                for t in json.loads(self._path.read_text()):
                    self._open[t["id"]] = Trade(**t)
            except Exception:
                pass

    def open(self, signal, qty: float, symbol: str = "") -> Trade | None:
        if qty <= 0:
            return None
        slip = signal.entry * (self.slippage_bps / 10_000)
        entry = signal.entry + (slip if signal.action == "LONG" else -slip)
        t = Trade(id=f"T{int(time.time()*1000)}", symbol=symbol, action=signal.action,
                  entry=entry, stop=signal.stop, target=signal.target, qty=qty,
                  opened_at=time.time())
        self._open[t.id] = t
        self._save()
        return t

    def open_count(self, symbol: str = "") -> int:
        if not symbol:
            return len(self._open)
        return sum(1 for t in self._open.values() if t.symbol == symbol)

    def settle(self, high: float, low: float, symbol: str = "") -> list[Trade]:
        """Close any trade whose stop or target is hit by the bar's high/low.
        If symbol given, only settles trades for that symbol."""
        closed = []
        for t in list(self._open.values()):
            if symbol and t.symbol != symbol:
                continue
            pnl = 0.0
            reason = ""
            if t.action == "LONG":
                loss_hit = low <= t.stop
                win_hit = (not loss_hit) and high >= t.target
            else:  # SHORT
                loss_hit = high >= t.stop
                win_hit = (not loss_hit) and low <= t.target
            if win_hit:
                pnl = abs(t.target - t.entry) * t.qty
                reason = "target"
            elif loss_hit:
                pnl = -abs(t.stop - t.entry) * t.qty
                reason = "stop"
            if reason:
                t.status = "WON" if pnl > 0 else "LOST"
                t.pnl = pnl
                t.reason = reason
                t.closed_at = time.time()
                closed.append(t)
                del self._open[t.id]
        if closed:
            self._save()
        return closed

    def force_close_all(self, reason: str = "flat") -> list[Trade]:
        """Close every open trade at the current (last-known) market price.
        Used for Dolvero's weekend-flat rule: must be flat before Friday close.
        Returns the closed trades (each marked with the reason; P&L uses the
        entry vs current spread — for paper this is an approximation)."""
        closed = []
        for t in list(self._open.values()):
            # paper: book at entry (no live price available here) — mark as flat.
            t.status = "CLOSED"
            t.reason = f"force_close:{reason}"
            t.closed_at = time.time()
            closed.append(t)
            del self._open[t.id]
        if closed:
            self._save()
        return closed

    def _save(self):
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps([asdict(t) for t in self._open.values()], indent=2))