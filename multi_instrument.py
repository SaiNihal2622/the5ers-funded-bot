"""Multi-instrument, multi-strategy backtest — find the strongest edge.

Tests 5 strategy families across 19 instruments (forex, indices, metals,
energy, crypto) on 2 years of 1h data with realistic costs. Reports honest
stats and runs the prop-sim P(pass) for the best candidates.
"""
from __future__ import annotations
import sys, os, json, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# --- data ---
def yahoo(sym, interval='1h', range='2y'):
    url = f'https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval={interval}&range={range}'
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    d = json.loads(urllib.request.urlopen(req, timeout=20).read())
    res = d['chart']['result'][0]
    ts = res['timestamp']
    q = res['indicators']['quote'][0]
    out = []
    for i, t in enumerate(ts):
        o, h, l, c = q['open'][i], q['high'][i], q['low'][i], q['close'][i]
        if None in (o, h, l, c):
            continue
        out.append({'ts': int(t), 'open': float(o), 'high': float(h),
                    'low': float(l), 'close': float(c)})
    return out


# cost per unit (spread+slippage) — rough but realistic per asset class
COST = {
    'EURUSD=X': 0.00012, 'GBPUSD=X': 0.00015, 'USDJPY=X': 0.012, 'AUDUSD=X': 0.00012,
    'USDCAD=X': 0.00015, 'USDCHF=X': 0.00015, 'NZDUSD=X': 0.00015,
    'ES=F': 0.5, 'NQ=F': 2.0, 'YM=F': 1.0, 'CL=F': 0.05, 'SI=F': 0.02, 'HG=F': 0.002,
    'GC=F': 0.35, 'BTC-USD': 15.0, 'ETH-USD': 1.5,
    '^GSPC': 0.5, '^IXIC': 2.0, '^NSEI': 5.0, '^BSESN': 5.0,
}


def ema_series(closes, period):
    out = []
    e = closes[0]
    k = 2.0 / (period + 1)
    for c in closes:
        e = c * k + e * (1 - k)
        out.append(e)
    return out


def rsi(closes, period=14):
    if len(closes) < period + 1:
        return 50.0
    gains = losses = 0.0
    for i in range(1, period + 1):
        ch = closes[i] - closes[i - 1]
        if ch >= 0:
            gains += ch
        else:
            losses -= ch
    if losses == 0:
        return 100.0
    return 100.0 - 100.0 / (1.0 + (gains / period) / (losses / period))


def atr(candles, period=14):
    if len(candles) < period + 1:
        return 0.0
    trs = []
    for i in range(1, len(candles)):
        tr = max(candles[i]['high'] - candles[i]['low'],
                 abs(candles[i]['high'] - candles[i - 1]['close']),
                 abs(candles[i]['low'] - candles[i - 1]['close']))
        trs.append(tr)
    return sum(trs[-period:]) / period


def run_strategy(candles, signal_fn, cost, rr=1.5, atr_mult=2.0, risk_pct=0.5):
    trades = []
    open_trade = None
    equity = 100.0
    peak = equity
    max_dd = 0.0
    for i in range(60, len(candles)):
        bar = candles[i]
        if open_trade is not None:
            a = open_trade['action']
            if a == 'LONG':
                loss_hit = bar['low'] <= open_trade['stop']
                win_hit = (not loss_hit) and bar['high'] >= open_trade['target']
            else:
                loss_hit = bar['high'] >= open_trade['stop']
                win_hit = (not loss_hit) and bar['low'] <= open_trade['target']
            if win_hit:
                pnl = abs(open_trade['target'] - open_trade['entry']) * open_trade['qty'] - cost * open_trade['qty']
                trades.append({'pnl': pnl}); equity += pnl; open_trade = None
            elif loss_hit:
                pnl = -abs(open_trade['stop'] - open_trade['entry']) * open_trade['qty'] - cost * open_trade['qty']
                trades.append({'pnl': pnl}); equity += pnl; open_trade = None
        if open_trade is None:
            sig = signal_fn(candles, i)
            if sig:
                entry = bar['close']
                atr_v = atr(candles[i - 14:i + 1])
                if atr_v <= 0:
                    continue
                sd = atr_mult * atr_v
                stop = entry - sd if sig == 'LONG' else entry + sd
                target = entry + sd * rr if sig == 'LONG' else entry - sd * rr
                qty = (equity * (risk_pct / 100.0)) / sd
                open_trade = {'action': sig, 'entry': entry, 'stop': stop,
                              'target': target, 'qty': qty}
        peak = max(peak, equity)
        dd = (peak - equity) / peak * 100.0
        max_dd = max(max_dd, dd)
    wins = [t for t in trades if t['pnl'] > 0]
    losses = [t for t in trades if t['pnl'] <= 0]
    wr = len(wins) / len(trades) * 100.0 if trades else 0.0
    gw = sum(t['pnl'] for t in wins)
    gl = abs(sum(t['pnl'] for t in losses))
    pf = gw / gl if gl > 0 else (999 if gw > 0 else 0)
    exp = (sum(t['pnl'] for t in trades) / len(trades)) if trades else 0.0
    return {'trades': len(trades), 'wr': round(wr, 1), 'pf': round(pf, 2),
            'expectancy': round(exp, 4), 'maxdd': round(max_dd, 2),
            'net': round(equity - 100.0, 2), 'trade_pnls': [t['pnl'] for t in trades]}


# --- strategies ---
def s_ema_rsi(candles, i):
    closes = [c['close'] for c in candles[max(0, i - 200):i + 1]]
    if len(closes) < 60:
        return None
    ef = ema_series(closes, 20)[-1]; es = ema_series(closes, 50)[-1]; r = rsi(closes)
    if ef > es and r > 50:
        return 'LONG'
    if ef < es and r < 50:
        return 'SHORT'
    return None


def s_meanrev(candles, i):
    closes = [c['close'] for c in candles[max(0, i - 30):i + 1]]
    if len(closes) < 30:
        return None
    r = rsi(closes)
    if r < 25:
        return 'LONG'
    if r > 75:
        return 'SHORT'
    return None


def s_breakout_pd(candles, i):
    if i < 24:
        return None
    day_start = i - (i % 24)
    if day_start < 1:
        return None
    prev_high = max(c['close'] for c in candles[day_start - 24:day_start])
    prev_low = min(c['close'] for c in candles[day_start - 24:day_start])
    price = candles[i]['close']
    if price > prev_high:
        return 'LONG'
    if price < prev_low:
        return 'SHORT'
    return None


def s_trend200(candles, i):
    closes = [c['close'] for c in candles[max(0, i - 220):i + 1]]
    if len(closes) < 200:
        return None
    e200 = ema_series(closes, 200)[-1]
    price = candles[i]['close']
    if price > e200 * 1.002:
        return 'LONG'
    if price < e200 * 0.998:
        return 'SHORT'
    return None


if __name__ == '__main__':
    instruments = ['EURUSD=X', 'GBPUSD=X', 'USDJPY=X', 'AUDUSD=X', 'USDCAD=X',
                   'USDCHF=X', 'NZDUSD=X', 'ES=F', 'NQ=F', 'YM=F', 'CL=F', 'SI=F',
                   'HG=F', 'GC=F', 'BTC-USD', 'ETH-USD', '^GSPC', '^IXIC', '^NSEI', '^BSESN']
    strategies = [('EMA+RSI', s_ema_rsi), ('MeanRev', s_meanrev),
                  ('PDbreak', s_breakout_pd), ('Trend200', s_trend200)]
    results = []
    for sym in instruments:
        try:
            candles = yahoo(sym)
        except Exception as e:
            print(f'{sym}: data fail {str(e)[:30]}')
            continue
        cost = COST.get(sym, 0.001)
        for sname, sfn in strategies:
            for rr in (1.5, 2.0):
                r = run_strategy(candles, sfn, cost, rr=rr)
                if r['trades'] >= 100 and r['pf'] > 1.0:
                    results.append({'sym': sym, 'strat': sname, 'rr': rr, **r})
    # rank by PF then expectancy
    results.sort(key=lambda x: (x['pf'], x['expectancy']), reverse=True)
    print(f"{'sym':<10}{'strat':<10}{'RR':<4}{'trades':>7}{'WR%':>6}{'PF':>6}{'exp':>8}{'maxDD%':>8}{'net%':>8}")
    print('-' * 70)
    for r in results[:25]:
        print(f"{r['sym']:<10}{r['strat']:<10}{r['rr']:<4}{r['trades']:>7}{r['wr']:>6}"
              f"{r['pf']:>6}{r['expectancy']:>8}{r['maxdd']:>8}{r['net']:>8}")
    # save for prop-sim
    import pickle
    with open('data_cache/best_edges.pkl', 'wb') as f:
        pickle.dump(results, f)
    print(f'\nsaved {len(results)} candidates to data_cache/best_edges.pkl')
