import ast

p = "main.py"
s = open(p, encoding="utf-8").read()

start = s.find('    print(f"\\n=== LIVE (paper)')
end = s.find("        except Exception as e:")
if start == -1 or end == -1:
    print("markers not found", start, end)
    raise SystemExit(1)

new_body = '''    print(f"\\n=== LIVE (paper) {symbols} | equity=${risk.state.equity:,.0f} | lev={risk.leverage}x ===")
    while True:
        try:
            for sym in symbols:
                if sym.upper() in ("XAUUSD", "GOLD", "GC=F", "XAU"):
                    candles = fetch_gold_klines(iv, bars)
                else:
                    candles = fetch_klines(sym, iv, bars)
                bar = candles[-1]
                # settle open trades for this symbol on the real path
                for t in broker.settle(bar.high, bar.low, symbol=sym):
                    risk.on_result(t.pnl)
                    rec = {"ts": time.time(), "symbol": sym, "action": t.action,
                           "qty": t.qty, "pnl": round(t.pnl, 2), "reason": t.reason,
                           "equity": round(risk.state.equity, 2)}
                    with open(logp, "a") as f:
                        f.write(json.dumps(rec) + "\\n")
                    print(f"[settle] {sym} {t.action} {t.reason} ${t.pnl:+.2f} "
                          f"equity=${risk.state.equity:,.0f}")
                # new signal if flat for this symbol and allowed
                can, reason = risk.status()
                if can and broker.open_count(sym) == 0:
                    sig = strat.evaluate(candles)
                    if sig:
                        # BRAIN: deterministic + LLM second opinion on the signal
                        bd = brain_decide(
                            {"action": sig.action, "entry": sig.entry,
                             "stop": sig.stop, "target": sig.target,
                             "reason": sig.reason},
                            logp, float(cfg["strategy"].get("risk_per_trade_pct", 0.5)))
                        if not bd["take"]:
                            print(f"[brain] {sym} SKIP {sig.action} ({bd['reason']})")
                        else:
                            qty = risk.size(sig.entry, sig.stop) * bd["qty_mult"]
                            t = broker.open(sig, qty, symbol=sym)
                            if t:
                                print(f"[open] {sym} {sig.action} qty={qty:.4f} "
                                      f"conf={bd['confidence']} "
                                      f"entry={sig.entry:.5f} stop={sig.stop:.5f} "
                                      f"target={sig.target:.5f} | {sig.reason}")
                if not can and ("breached" in reason.lower() or "passed" in reason.lower()):
                    print(f"[prop-bot] {reason}")
                    return
'''
s = s[:start] + new_body + s[end:]
open(p, "w", encoding="utf-8").write(s)
ast.parse(s)
print("SYNTAX OK")
