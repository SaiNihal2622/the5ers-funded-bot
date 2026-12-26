# Crypto Futures Prop-Firm Bot

A trend-following bot designed to **pass a crypto prop-firm evaluation** (HyroTrader,
Crypto Fund Trader, FundedNext, FTMO-crypto, The Funded Trader, Kraken Prop, etc.).

## The model (verified real)
- Pay a challenge fee ($35–$600) → get a **simulated** account ($10k–$200k)
- **Pass the evaluation**: hit the profit target (~8%) WITHOUT breaching the
  daily-loss (~5%) or max-drawdown (~10%) limits
- Get funded → keep **70–90% of profits** as payout
- You risk only the challenge fee (low downside), not the full account

## How it works
- **Strategy** (`strategy.py`): EMA-crossover + RSI filter, ATR stop, 2R take-profit
- **Risk** (`risk.py`): enforces the prop rules (daily loss, max drawdown, profit
  target) and sizes positions so a single trade risks only ~0.5% of equity
- **Bot** (`bot.py`): fetches real BTC/ETH futures data, trades paper, logs results

## Run
```
python bot.py
```
Config in `config.yaml` (symbol, leverage, prop rules, strategy params).

## Honest status
- **Working**: fetches real market data, generates signals, enforces prop rules,
  logs trades, tracks equity/drawdown.
- **Paper sim**: the P&L uses a simplified ~55% win-rate assumption. **Before any
  real prop-firm challenge, it must be forward-tested** on live data to confirm the
  strategy actually passes (consistent small wins, never breaches daily loss/drawdown).
- **Not yet validated**: a prop eval is a strict risk problem — the strategy must
  prove it can hit +8% without a single breach. That requires a forward-test run.

## Next steps
1. Forward-test on live data for several days (does it hit +8% without breach?)
2. If it passes consistently, buy a small challenge ($50–100) and run it on the sim
3. Scale the challenge size as it proves out
