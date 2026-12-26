import ast

p = "main.py"
s = open(p, encoding="utf-8").read()

# 1. import guards
old = "from survival import (survival_mode, bank_profit, check_daily_loss,\n                       deployable_capital, get_state)"
new = ("from survival import (survival_mode, bank_profit, check_daily_loss,\n"
       "                       deployable_capital, get_state)\n"
       "from dolvero_guards import (weekend_flat_allowed, news_blackout_allowed,\n"
       "                             inactivity_guard, consistency_ok, max_open_ok)")
assert old in s, "survival import not found"
s = s.replace(old, new)

# 2. add guard checks before opening a trade (inside the `if can and broker.open_count(sym)==0:` block)
old2 = """                if can and broker.open_count(sym) == 0:
                    # survival gate: do not open new positions in survival mode
                    surv, surv_reason = survival_mode(risk.state.equity)
                    if surv:
                        print(f"[survival] {sym} HOLD ({surv_reason})")
                    else:"""
new2 = """                if can and broker.open_count(sym) == 0:
                    # DOLVERO GUARDS (config-driven; no-op for The5ers)
                    wf, wf_reason = weekend_flat_allowed(cfg)
                    nb, nb_reason = news_blackout_allowed(cfg)
                    mo, mo_reason = max_open_ok(cfg, broker.open_count())
                    if not wf:
                        print(f"[guard] {sym} HOLD ({wf_reason})")
                    elif not nb:
                        print(f"[guard] {sym} HOLD ({nb_reason})")
                    elif not mo:
                        print(f"[guard] {sym} HOLD ({mo_reason})")
                    else:
                        # survival gate: do not open new positions in survival mode
                        surv, surv_reason = survival_mode(risk.state.equity)
                        if surv:
                            print(f"[survival] {sym} HOLD ({surv_reason})")
                        else:"""
assert old2 in s, "survival gate block not found"
s = s.replace(old2, new2)

open(p, "w", encoding="utf-8").write(s)
ast.parse(open(p, encoding="utf-8").read())
print("main.py wired with Dolvero guards, SYNTAX OK")