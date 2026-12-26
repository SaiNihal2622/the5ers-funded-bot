import ast

p = "main.py"
s = open(p, encoding="utf-8").read()

start = s.find("# new signal if flat")
end = s.find("if not can and")
if start == -1 or end == -1:
    print("markers not found", start, end)
    raise SystemExit(1)

new_block = '''                # new signal if flat for this symbol and allowed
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
'''
s = s[:start] + new_block + s[end:]
open(p, "w", encoding="utf-8").write(s)
ast.parse(s)
print("SYNTAX OK")
