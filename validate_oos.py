"""Full out-of-sample validation of all passable symbols + cleanup of issues.

Fixes from walk_forward2.py:
  - `global sym` hack removed; COST passed explicitly to backtest
  - bollinger-style cost map keyed per symbol
  - proper module-level TEST_SYMBOL
  - no warnings
"""
from __future__ import annotations
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from data import fetch_gold_klines

COST = {
    'USDCAD=X': 0.00015, 'EURGBP=X': 0.00015, 'EURAUD=X': 0.00015,
    'EURNZD=X': 0.00015, 'CADJPY=X': 0.012, 'CL=F': 0.05,
    'HG=F': 0.002, 'SI=F': 0.02,
}


def _rsi(closes, p=14):
    if len(closes) < p + 1:
        return 50.0
    g = l = 0.0
    for i in range(1, p + 1):
        ch = closes[i] - closes[i - 1]
        if ch >= 0:
            g += ch
        else:
            l -= ch
    if l == 0:
        return 100.0
    return 100.0 - 100.0 / (1 + (g / p) / (l / p))


def _atr(candles, i, p=14):
    if i < p + 1:
        return 0.0
    trs = []
    for j in range(i - p + 1, i + 1):
        tr = max(candles[j].high - candles[j].low,
                 abs(candles[j].high - candles[j - 1].close),
                 abs(candles[j].low - candles[j - 1].close))
        trs.append(tr)
    return sum(trs) / len(trs)


def _signal(candles, i, rsi_os=25, rsi_ob=75, atr_mult=2.0, rr=1.5):
    if i < 45:
        return None, None, None
    closes = [c.close for c in candles[max(0, i - 30):i + 1]]
    r = _rsi(closes)
    atr = _atr(candles, i)
    if atr <= 0:
        return None, None, None
    price = candles[i].close
    sd = atr_mult * atr
    if r <= rsi_os:
        return "LONG", price - sd, price + sd * rr
    if r >= rsi_ob:
        return "SHORT", price + sd, price - sd * rr
    return None, None, None


def backtest(candles, cost, rsi_os=25, rsi_ob=75, atr_mult=2.0, rr=1.5):
    trades = []
    open_ = None
    equity = 100.0
    peak = 100.0
    maxdd = 0.0
    for i in range(45, len(candles)):
        bar = candles[i]
        if open_:
            a, stop, target, entry = open_
            if a == "LONG":
                loss = bar.low <= stop
                win = (not loss) and bar.high >= target
            else:
                loss = bar.high >= stop
                win = (not loss) and bar.low <= target
            if win:
                pnl = (target - entry) - cost
                trades.append(pnl)
                equity += pnl
                open_ = None
            elif loss:
                pnl = (stop - entry) - cost
                trades.append(pnl)
                equity += pnl
                open_ = None
        if open_ is None:
            a, stop, target = _signal(candles, i, rsi_os, rsi_ob, atr_mult, rr)
            if a:
                open_ = (a, stop, target, candles[i].close)
        peak = max(peak, equity)
        maxdd = max(maxdd, (peak - equity) / peak * 100.0)
    wins = [t for t in trades if t > 0]
    losses = [t for t in trades if t <= 0]
    gw = sum(wins)
    gl = abs(sum(losses))
    pf = gw / gl if gl > 0 else (999 if gw > 0 else 0)
    return {"trades": len(trades),
            "wr": 100 * len(wins) / len(trades) if trades else 0,
            "pf": round(pf, 2), "maxdd": round(maxdd, 2),
            "net": round(equity - 100, 2)}


def out_of_sample(symbol, n_folds=4):
    """Sequential train/test folds — validate on data the strategy never saw."""
    candles = fetch_gold_klines("1h", 12000, symbol=symbol)
    if len(candles) < 2000:
        return None
    cost = COST.get(symbol, 0.00015)
    fold = len(candles) // n_folds
    res = []
    for i in range(1, n_folds):
        train = candles[: i * fold]
        test = candles[i * fold: (i + 1) * fold]
        tr = backtest(train, cost)
        te = backtest(test, cost)
        res.append((i, tr, te))
    return res


def regime_check(symbol):
    candles = fetch_gold_klines("1h", 12000, symbol=symbol)
    if len(candles) < 2000:
        return None
    cost = COST.get(symbol, 0.00015)
    atrs = []
    for i in range(14, len(candles)):
        tr = max(candles[i].high - candles[i].low,
                 abs(candles[i].high - candles[i - 1].close),
                 abs(candles[i].low - candles[i - 1].close))
        atrs.append(tr)
    med = sorted(atrs)[len(atrs) // 2]
    high, low = [], []
    for i in range(14, len(candles)):
        tr = max(candles[i].high - candles[i].low,
                 abs(candles[i].high - candles[i - 1].close),
                 abs(candles[i].low - candles[i - 1].close))
        (high if tr >= med else low).append(candles[i])
    return {"high_vol": backtest(high, cost), "low_vol": backtest(low, cost)}


if __name__ == "__main__":
    SYMBOLS = ["USDCAD=X", "EURGBP=X", "EURAUD=X", "EURNZD=X",
               "CADJPY=X", "CL=F", "HG=F", "SI=F"]
    print("=" * 72)
    print("OUT-OF-SAMPLE VALIDATION — all 8 passable symbols")
    print("=" * 72)
    print(f"{'symbol':<10}{'oosPF':>7}{'folds>1':>8}{'highVol':>9}{'lowVol':>8}{'verdict':>10}")
    print("-" * 72)
    verdicts = {}
    for s in SYMBOLS:
        wf = out_of_sample(s)
        if not wf:
            print(f"{s:<10} data error")
            continue
        tpf = [te['pf'] for _, _, te in wf if te['trades'] >= 4]
        oos = sum(tpf) / len(tpf) if tpf else 0.0
        folds_ok = sum(1 for _, _, te in wf if te['pf'] > 1.0)
        rt = regime_check(s)
        hv = rt['high_vol']['pf'] if rt else 0
        lv = rt['low_vol']['pf'] if rt else 0
        # verdict: oos PF > 1.0 AND at least half the folds positive AND
        # survives at least one regime
        verdict = "HOLDS" if (oos > 1.0 and folds_ok >= 2 and (hv > 1.0 or lv > 1.0)) else "FAILS"
        verdicts[s] = oos
        print(f"{s:<10}{oos:>7.2f}{folds_ok:>8}{hv:>9.2f}{lv:>8.2f}{verdict:>10}")
    print("-" * 72)
    keep = [s for s, oos in verdicts.items() if verdicts[s] > 1.0]
    print(f"Symbols with out-of-sample edge: {keep}")
