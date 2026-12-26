# The5ers Funded Bot — Production System

**Entity:** `~/.minimax-agent/projects/the5ers-funded-bot/`
**Purpose:** Pass a The5ers High Stakes prop-firm evaluation by trading copper
(HG=F) mean-reversion with a full brain + survival engine. Paper-first; real
money gated behind a validated forward-test.

## The system (not a template)

This is a production-grade autonomous trading system, mirroring the Kotak
Neo and crypto-options bots. It has a **brain** (deterministic + LLM), a
**survival engine** (earn-or-die), and a **self-healing** operations layer.

### Architecture
```
data/        → real market data (Yahoo GC=F/HG=F/etc) + indicators
strategy/    → MeanReversionStrategy (RSI 25/75 fade) + TrendStrategy
brain.py     → deterministic scoring (WR/trend/R:R/expectancy) + NOUS LLM
survival.py  → 40/60 profit split, survival floor, human-reset kill switch
risk/        → prop rules (daily loss, max DD, profit target) + sizing
execution/   → paper broker (real fills, slippage, fees)
prop_sim.py  → Monte Carlo risk sweep (P(pass) + EV before paying any fee)
main.py      → orchestrator (data → strategy → brain → risk → execution)
scripts/     → ops layer (watchdog, monitor, self-audit, self-tune, dashboard)
```

### The brain (take only the best trades)
- **Deterministic:** scores each signal by recent WR, trend (improving/
  declining), R:R quality, and expectancy. Cold/losing → downsize; hot → full.
- **LLM (NOUS):** second opinion when deterministic is uncertain (0.2-0.6).
  Can only downsize/skip when data is genuinely uncertain — never overrides
  a strong statistical edge.
- **Survival gate:** will not open positions in survival mode.

### The survival engine (earn or die)
- **40/60 split:** 40% of realized profit redeployable, 60% banked & locked.
- **Survival floor:** stop new positions if equity < 50% of start.
- **Kill switch:** 5% daily loss trips it; **human-reset-only** (LLM can't
  re-arm itself). State: `data_cache/survival_state.json`.

### Operations (self-healing, runs 24/7)
| Task | Freq | Job |
|---|---|---|
| `watchdog.ps1` | 2 min | Restart bot if dead (matches `main\.py` only) |
| `monitor.py` | 1 min | Toast alerts on trades + keeps servers alive |
| `self_audit.py` | 15 min | Health check, auto-restart stalled bot |
| `self_tune.py` | 6h | Re-backtest + Monte Carlo, adapt risk to edge |
| `live_dashboard.py` | :8512 | Live view (equity, P&L, trades, alerts) |
| `status_api.py` | :8513 | JSON health endpoint |
| `daily_report.py` | daily | Writes `data_cache/daily_report.md` |

## Current config (The5ers High Stakes Classic 2-Step)
- **Instruments:** ALL non-crypto — 32 symbols (forex majors + crosses, gold
  GC=F, copper HG=F, silver SI=F, oil CL=F, indices ES/NQ/YM/^GSPC/^IXIC).
  NO crypto. 1:100 leverage.
- **BEST-OF-BEST gate:** the bot backtests every symbol and trades ONLY the
  passable set (PF>1, P(pass)>=40%, EV>0). Losers (EURUSD PF 0.4, etc.) are
  excluded automatically. Currently trading 8: USDCAD=X, EURGBP=X, EURAUD=X,
  EURNZD=X, CADJPY=X, HG=F, SI=F, CL=F.
- **Rules:** P1 8% → P2 5%, 5% daily loss, 10% max DD, 3 profitable days
- **Split:** 80% → 100% | **Fee:** $22/account | **Payout:** 14 days, min $150
- **Strategy:** mean-reversion, 0.4% risk/trade, brain + survival

## Status endpoints
- Dashboard: `http://localhost:8512`
- Status API: `http://localhost:8513/status`

## Go-live policy
1. Paper-trade until the strategy proves a real edge on live data
2. Buy 1 test account ($22) → validate the payout pipeline end-to-end
3. Only then scale to 3 accounts ($66) + MT5 automation
