# Graph Report - the5ers-funded-bot  (2026-12-21)

## Corpus Check
- 60 files · ~30,284 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 511 nodes · 739 edges · 28 communities detected
- Extraction: 88% EXTRACTED · 12% INFERRED · 0% AMBIGUOUS · INFERRED: 86 edges (avg confidence: 0.72)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- [[_COMMUNITY_Community 0|Community 0]]
- [[_COMMUNITY_Community 1|Community 1]]
- [[_COMMUNITY_Community 2|Community 2]]
- [[_COMMUNITY_Community 3|Community 3]]
- [[_COMMUNITY_Community 4|Community 4]]
- [[_COMMUNITY_Community 5|Community 5]]
- [[_COMMUNITY_Community 6|Community 6]]
- [[_COMMUNITY_Community 7|Community 7]]
- [[_COMMUNITY_Community 8|Community 8]]
- [[_COMMUNITY_Community 9|Community 9]]
- [[_COMMUNITY_Community 10|Community 10]]
- [[_COMMUNITY_Community 11|Community 11]]
- [[_COMMUNITY_Community 12|Community 12]]
- [[_COMMUNITY_Community 13|Community 13]]
- [[_COMMUNITY_Community 14|Community 14]]
- [[_COMMUNITY_Community 15|Community 15]]
- [[_COMMUNITY_Community 16|Community 16]]
- [[_COMMUNITY_Community 17|Community 17]]
- [[_COMMUNITY_Community 18|Community 18]]
- [[_COMMUNITY_Community 19|Community 19]]
- [[_COMMUNITY_Community 20|Community 20]]
- [[_COMMUNITY_Community 21|Community 21]]
- [[_COMMUNITY_Community 22|Community 22]]
- [[_COMMUNITY_Community 23|Community 23]]
- [[_COMMUNITY_Community 24|Community 24]]
- [[_COMMUNITY_Community 25|Community 25]]
- [[_COMMUNITY_Community 26|Community 26]]
- [[_COMMUNITY_Community 40|Community 40]]

## God Nodes (most connected - your core abstractions)
1. `TrendStrategy` - 22 edges
2. `live_loop()` - 16 edges
3. `MT5Bridge` - 16 edges
4. `PropRisk` - 14 edges
5. `RiskEngine` - 14 edges
6. `PaperFallback` - 10 edges
7. `_fetch_all()` - 10 edges
8. `fetch_gold_klines()` - 10 edges
9. `PaperBroker` - 10 edges
10. `Candle` - 9 edges

## Surprising Connections (you probably didn't know these)
- `Orchestrator — 1-second real-time MT5 Quant Brain for FTM Instant Standard. Stre` --uses--> `TrendStrategy`  [INFERRED]
  main.py → strategy.py
- `Single-strategy backtest over real candles. Settlement uses intra-bar     high/l` --uses--> `TrendStrategy`  [INFERRED]
  strategy_factory.py → strategy.py
- `main()` --calls--> `TrendStrategy`  [INFERRED]
  bot.py → strategy\__init__.py
- `Crypto futures prop-firm bot — main loop (paper execution, real market data).  R` --uses--> `TrendStrategy`  [INFERRED]
  bot.py → strategy.py
- `Fetch recent candles from a public exchange API (real market data).` --uses--> `TrendStrategy`  [INFERRED]
  bot.py → strategy.py

## Communities

### Community 0 - "Community 0"
Cohesion: 0.1
Nodes (28): _bybit_fetch(), Candle, _fetch_all(), fetch_gold_klines(), fetch_klines(), _frankfurter_fetch(), _gateio_fetch(), Indicators (+20 more)

### Community 1 - "Community 1"
Cohesion: 0.1
Nodes (23): PaperBroker, Execution layer — paper fills, order/Trade tracking, P&L. Multi-symbol., Simulates a futures exchange. Fills at the signal price, settles at stop     (l, Close any trade whose stop or target is hit by the bar's high/low.         If s, Close every open trade at the current (last-known) market price.         Used f, Trade, bot_alive(), log() (+15 more)

### Community 2 - "Community 2"
Cohesion: 0.08
Nodes (11): build_broker(), MT5Bridge, PaperFallback, mt5_bridge.py — FundedNext Stellar execution via MetaTrader5 (VPS & EA add-on)., Return live balance, equity, profit, and today's realized PnL from MT5., Fetch real-time broker OHLCV candles directly from MT5., Convert dollar risk into exact MT5 lot size using tick_value & tick_size., 1-second breakeven (+1R) & trailing stop (1.2*ATR) on open MT5 positions. (+3 more)

### Community 3 - "Community 3"
Cohesion: 0.11
Nodes (14): BacktestResult, Backtest engine — run the strategy on real historical data to get honest trade, Walk real candles, generate signals, settle stops/targets on the actual     mar, run_backtest(), MeanReversionStrategy, RSI-extreme mean reversion with a TREND-REGIME GATE.      Core: fade overbough, Return ('up'|'down'|'flat', strength). Slope = (EMA_now-EMA_{k ago})/k, Return a trade signal or None (no trade). (+6 more)

### Community 4 - "Community 4"
Cohesion: 0.12
Nodes (23): _candles_to_df(), _ema(), ensemble_decision(), quant_signal_mtf(), quant_ensemble.py — Multi-strategy Quant Firm Ensemble. Combines:   1. Smart Mon, Multi-timeframe Quant Brain signal (returns Signal or None).     Uses LONG/SHORT, Return (signal, confidence, rationale)., Allow trading during London/NY (07:00-20:00 UTC), block +-5m around 22:00 UTC ro (+15 more)

### Community 5 - "Community 5"
Cohesion: 0.11
Nodes (19): MonteCarloResult, Monte Carlo prop-firm simulator — PASS PROBABILITY and EXPECTED VALUE of a chall, Convert each trade's absolute pnl to a % of equity (for bootstrap)., Run one challenge. Returns PASS or BREACH., run_monte_carlo(), simulate_one(), trade_outcomes_pct(), Strategy layer — produces trade signals from features.  Follows the options bo (+11 more)

### Community 6 - "Community 6"
Cohesion: 0.11
Nodes (23): decide(), deterministic_score(), llm_opinion(), _load_gemini_key(), _load_market_brief(), _load_nous_key(), brain.py — the futures prop bot's brain (full system, not a template).  Mirror, Load the intel-cortex brief if present. Returns {} if absent/stale     (gracefu (+15 more)

### Community 7 - "Community 7"
Cohesion: 0.13
Nodes (15): fetch_klines(), load_config(), main(), Crypto futures prop-firm bot — main loop (paper execution, real market data).  R, Fetch recent candles from a public exchange API (real market data)., Paper P&L: assume the trade reaches target (win) or stop (loss)., simulate_trade(), PropRisk (+7 more)

### Community 8 - "Community 8"
Cohesion: 0.12
Nodes (22): consistency_ok(), inactivity_guard(), max_open_ok(), news_blackout_allowed(), _now_utc(), _ny_time(), dolvero_guards.py — Dolvero-specific rule guards.  Dolvero's $12 Instant accou, Dolvero: max 5 concurrent positions. (+14 more)

### Community 9 - "Community 9"
Cohesion: 0.12
Nodes (19): _bot_pids(), _bot_pids_fallback(), _check_bot_alive(), _check_data_fresh(), _check_edge_gate(), _check_guards_on(), _check_no_breach(), _check_single_book() (+11 more)

### Community 10 - "Community 10"
Cohesion: 0.13
Nodes (6): as_cands(), atr(), bt(), Cand, generate(), main()

### Community 11 - "Community 11"
Cohesion: 0.2
Nodes (17): bank_profit(), check_daily_loss(), deployable_capital(), get_state(), _now_iso(), Survival engine — the "earn or die" layer for the futures prop bot.  Adapted fro, Trip the kill switch (human-reset-only)., Human-only reset of the kill switch. (+9 more)

### Community 12 - "Community 12"
Cohesion: 0.17
Nodes (10): BaseHTTPRequestHandler, H, Crypto Futures Prop Bot — live dashboard. Self-contained, no deps beyond stdlib., read_json(), recent_trades(), render(), tail_log(), Prop system status endpoint — single JSON view of the whole system.  GET /stat (+2 more)

### Community 13 - "Community 13"
Cohesion: 0.17
Nodes (15): atr(), ema_series(), Multi-strategy backtest on gold — find a real edge for The5ers.  Tests several s, Previous-day high/low breakout continuation., Mean reversion: RSI extremes fade back to mean., Asian range breakout during London/NY (hours 8-20 UTC)., Trend: price above 200-EMA + higher swing low retest -> LONG., Generic backtest: signal_fn(candles, i) -> 'LONG'/'SHORT'/None.     Enters at cl (+7 more)

### Community 14 - "Community 14"
Cohesion: 0.2
Nodes (5): PropState, Risk layer — prop-firm rules, position sizing, and a breach guard.  The prop-f, Size so a stop-loss risks `risk_per_trade_pct` of equity, capped by         lev, (can_trade, reason). Checks all prop rules. Returns the breach/pass         rea, RiskEngine

### Community 15 - "Community 15"
Cohesion: 0.19
Nodes (6): as_cands(), atr(), bt(), Cand, generate(), main()

### Community 16 - "Community 16"
Cohesion: 0.27
Nodes (12): fetch_context_for(), fetch_news_headlines(), gather(), llm_brief(), _load_key_and_base(), main(), Pull live finance news headlines via agent-reach (rss) so the brain     sees REA, Distill raw market context into a compact, honest advisory. Returns a     minima (+4 more)

### Community 17 - "Community 17"
Cohesion: 0.22
Nodes (6): as_cands(), atr(), bt(), Cand, generate(), main()

### Community 18 - "Community 18"
Cohesion: 0.21
Nodes (7): as_cands(), atr(), backtest_candidate(), Cand, generate_population(), main(), Single-strategy backtest over real candles. Settlement uses intra-bar     high/l

### Community 19 - "Community 19"
Cohesion: 0.26
Nodes (10): _last_state(), load_offset(), main(), new_trades(), now(), Prop system monitor — watches the bot and fires alerts on every event.  This i, Was the flag already true on the last check? (avoid re-alerting)., Windows toast via PowerShell (only fires on the user's desktop session). (+2 more)

### Community 20 - "Community 20"
Cohesion: 0.24
Nodes (9): decode_actions(), health_bytes(), poll_actions(), Check the bot's directive file and decode brain signals.      The signal-writer, Compact health payload the dashboard can render., Append one real outcome row for a bot so the evolve-daemon sees it.      Args:, Turn a broadcast/control signal into concrete, bot-actionable directives., record_outcome() (+1 more)

### Community 21 - "Community 21"
Cohesion: 0.27
Nodes (8): atr(), ema_series(), Multi-instrument, multi-strategy backtest — find the strongest edge.  Tests 5 st, rsi(), run_strategy(), s_ema_rsi(), s_meanrev(), s_trend200()

### Community 22 - "Community 22"
Cohesion: 0.29
Nodes (10): atr(), atr_percentile(), classify_regime(), ema(), gate(), trend_up / trend_down / ranging, via EMA(50) slope in ATR units., Current ATR as a percentile of its own recent distribution (0-1)., Map a UTC hour to a named session (approx). (+2 more)

### Community 23 - "Community 23"
Cohesion: 0.27
Nodes (9): best_risk(), Prop-firm Monte Carlo — models The5ers High Stakes EXACTLY and sweeps risk.  Key, Highest P(pass) with positive EV — the sizing that maximizes passing., Convert each trade's absolute pnl to a % of equity (for bootstrap)., Run one phase. Returns (result, days). result in PASS/BREACH_DAILY/BREACH_MAX., RiskSweepResult, run_risk_sweep(), simulate_one_phase() (+1 more)

### Community 24 - "Community 24"
Cohesion: 0.43
Nodes (6): fetch_candles(), forecast(), _load(), main(), kronos_cortex.py — Kronos financial foundation model as a per-symbol forecast da, Reuse the bot's candle fetcher for consistency with what it trades.

### Community 25 - "Community 25"
Cohesion: 0.6
Nodes (4): bot_data_dir(), main(), push_directive(), Resolve the ACTUAL bot directory, preferring the `-bot` suffixed dir.      Some

### Community 26 - "Community 26"
Cohesion: 0.67
Nodes (1): Futures prop bot — daily report. Writes data_cache/daily_report.md.

### Community 40 - "Community 40"
Cohesion: 1.0
Nodes (1): Full EMA series for backtesting.

## Knowledge Gaps
- **112 isolated node(s):** `brain.py — the futures prop bot's brain (full system, not a template).  Mirror`, `Read the shared NOUS_API_KEY (Kotak credentials.env).`, `Read recent trades from the journal (trades.jsonl).`, `Win rate, expectancy, trend from the journal.`, `Full deterministic scoring (mirrors crypto brain). Returns confidence 0-1.` (+107 more)
  These have ≤1 connection - possible missing edges or undocumented components.
- **Thin community `Community 26`** (3 nodes): `main()`, `daily_report.py`, `Futures prop bot — daily report. Writes data_cache/daily_report.md.`
  Too small to be a meaningful cluster - may be noise or needs more connections extracted.
- **Thin community `Community 40`** (1 nodes): `Full EMA series for backtesting.`
  Too small to be a meaningful cluster - may be noise or needs more connections extracted.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `live_loop()` connect `Community 8` to `Community 0`, `Community 1`, `Community 2`, `Community 3`, `Community 4`, `Community 5`, `Community 11`, `Community 14`?**
  _High betweenness centrality (0.273) - this node is a cross-community bridge._
- **Why does `fetch_gold_klines()` connect `Community 0` to `Community 8`, `Community 17`, `Community 10`, `Community 3`?**
  _High betweenness centrality (0.172) - this node is a cross-community bridge._
- **Why does `build_broker()` connect `Community 2` to `Community 8`?**
  _High betweenness centrality (0.080) - this node is a cross-community bridge._
- **Are the 15 inferred relationships involving `TrendStrategy` (e.g. with `Crypto futures prop-firm bot — main loop (paper execution, real market data).  R` and `Fetch recent candles from a public exchange API (real market data).`) actually correct?**
  _`TrendStrategy` has 15 INFERRED edges - model-reasoned connections that need verification._
- **Are the 11 inferred relationships involving `live_loop()` (e.g. with `RiskEngine` and `MeanReversionStrategy`) actually correct?**
  _`live_loop()` has 11 INFERRED edges - model-reasoned connections that need verification._
- **Are the 4 inferred relationships involving `PropRisk` (e.g. with `Crypto futures prop-firm bot — main loop (paper execution, real market data).  R` and `Fetch recent candles from a public exchange API (real market data).`) actually correct?**
  _`PropRisk` has 4 INFERRED edges - model-reasoned connections that need verification._
- **Are the 3 inferred relationships involving `RiskEngine` (e.g. with `live_loop()` and `test_risk_blocks_breach()`) actually correct?**
  _`RiskEngine` has 3 INFERRED edges - model-reasoned connections that need verification._