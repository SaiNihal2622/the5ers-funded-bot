"""
strategy_selector.py — the brain's strategy DECISION layer (Kotak-level).

Runs the full strategy library each cycle, classifies the live regime, and
picks which strategy should fire THIS bar. It is a *selector*, not a signal
engine: it never synthesizes trades, it just chooses among real strategies.

Decision factors (all data-driven, no social/news):
  1. Regime: EMA-slope trend strength + ATR volatility state.
     - STRONG_TREND  -> trend-following (TrendStrategy) prefers
     - RANGING       -> mean-reversion (MeanReversionStrategy) prefers
  2. Live edge per strategy from the trade journal (recent window):
     whichever strategy has shown better recent PF/WR on THIS symbol gets a
     confidence bonus (self-learning allocation).
  3. Confluence: if both agree on direction, that signal is elevated.

Output: pick(strategy_name, confidence, reason). main.py then calls the chosen
strategy's evaluate() and runs brain_decide on top as usual.
"""
from __future__ import annotations
import json
import os
from pathlib import Path
from strategy import MeanReversionStrategy, TrendStrategy, Indicators

ROOT = Path(__file__).resolve().parent


class StrategySelector:
    def __init__(self, cfg: dict):
        s = cfg.get("strategy", {})
        self.meanrev = MeanReversionStrategy(cfg)
        self.trend = TrendStrategy(cfg)
        # regime classification params (config-tunable)
        self.regime_ema = int(s.get("regime_ema", 50))
        self.regime_min = float(s.get("regime_min_atr", 0.35))     # strong trend threshold
        self.range_max   = float(s.get("range_max_atr", 0.18))     # below this = strong ranging
        self.vol_period  = int(s.get("atr_period", 14))
        # journal self-learning window
        self.edge_window = int(s.get("selector_window", 30))       # last N trades per symbol
        self.edge_boost  = float(s.get("selector_edge_boost", 0.10))

    # ---- regime classification -------------------------------------------------
    def _regime(self, candles):
        """('trend_up'|'trend_down'|'ranging', strength). Slope in ATR-units/bar."""
        if len(candles) < self.regime_ema + 3:
            return "ranging", 0.0
        ema_s = Indicators.series([c.close for c in candles], self.regime_ema)
        if len(ema_s) < 5:
            return "ranging", 0.0
        now, back = ema_s[-1], ema_s[-6]
        atr = Indicators.atr(candles, self.vol_period) or 1e-9
        slope = (now - back) / 5.0 / atr
        if slope > self.regime_min:
            return "trend_up", slope
        if slope < -self.regime_min:
            return "trend_down", -slope
        if abs(slope) <= self.range_max:
            return "ranging", 0.0
        return "ranging", abs(slope)

    # ---- journal-based live edge per strategy --------------------------------
    def _live_edge(self, symbol: str) -> dict:
        """Recent per-strategy PF from the journal. Returns truthiness for each."""
        stats = {"meanrev": None, "trend": None}
        jp = ROOT / "data_cache" / "trades.jsonl"
        if not jp.exists():
            return stats
        rows = []
        try:
            for line in jp.read_text(encoding="utf-8", errors="ignore").splitlines():
                if not line.strip():
                    continue
                t = json.loads(line)
                if t.get("symbol", "").upper() == str(symbol).upper():
                    rows.append(t)
        except Exception:
            return stats
        rows = rows[-self.edge_window:]
        if len(rows) < 5:
            return stats
        # strategy attribution: honors "strategy" tag if the journal records it,
        # else fall back to action (long=meanrev-ish, short=trend-ish is not
        # reliable, so only attribute when the tag exists).
        for strat in ("meanrev", "trend"):
            sel = [t for t in rows if t.get("strategy") == strat]
            if len(sel) < 5:
                continue
            wins = [t for t in sel if t.get("pnl", 0) > 0]
            losses = [t for t in sel if t.get("pnl", 0) <= 0]
            gw = sum(max(t.get("pnl", 0), 0) for t in sel)
            gl = -sum(min(t.get("pnl", 0), 0) for t in sel)
            if gl <= 0:
                stats[strat] = 2.0 if gw > 0 else 1.0
            else:
                stats[strat] = len(wins) / max(len(sel), 1) + gw / max(gl, 1e-9)
        return stats

    # ---- decision --------------------------------------------------------------
    def decide(self, candles, symbol: str = "") -> dict:
        """
        Returns {"strategy": "meanrev"|"trend", "confidence": float,
                 "reason": str, "regime": str, "confluence": bool}.
        confidence = base regime preference + live-edge bonus (0..~1.2).
        """
        reg, strength = self._regime(candles)
        edge = self._live_edge(symbol)

        # base preference from regime
        if reg in ("trend_up", "trend_down"):
            base_strat, conf = "trend", 0.60 + min(strength, 0.5) * 0.3
        else:
            base_strat, conf = "meanrev", 0.60

        # both strategies fire; capture confluence
        sig_m = self.meanrev.evaluate(candles)
        sig_t = self.trend.evaluate(candles)
        conflu = bool(sig_m and sig_t and sig_m.action == sig_t.action)
        if conflu:
            conf = min(conf + 0.15, 1.1)

        # live-edge bonus / penalty
        e_m, e_t = edge.get("meanrev"), edge.get("trend")
        if e_m is not None and e_t is not None and e_m != e_t:
            if (e_m > e_t) == (base_strat == "meanrev"):
                conf += self.edge_boost
            else:
                # journal favours the OTHER strategy -> switch toward it
                base_strat = "meanrev" if e_m > e_t else "trend"
                conf = min(conf + self.edge_boost * 0.5 + 0.05, 1.1)
        reason = f"regime={reg}"
        if conflu:
            reason += " CONFLUENCE"
        if e_m is not None or e_t is not None:
            reason += f" edge(mr={e_m is not None},tr={e_t is not None})"
        sel = self.meanrev if base_strat == "meanrev" else self.trend
        return {"strategy": base_strat, "confidence": round(conf, 3),
                "reason": reason, "regime": reg, "confluence": conflu,
                "evaluate": sel.evaluate, "sel": sel}
