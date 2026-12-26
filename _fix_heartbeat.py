import ast

p = "main.py"
s = open(p, encoding="utf-8").read()

old = '''    print(f"\\n=== LIVE (paper) {symbols} | equity=${risk.state.equity:,.0f} | lev={risk.leverage}x ===")
        # Heartbeat written EVERY loop iteration regardless of trade activity —
        # lets operators distinguish "alive & quiet" from "stale & hung" (Kotak
        # liveness.json pattern). Critical: the loop legitimately prints nothing
        # on idle bars (no signal/no guard-trigger), so liveness is the ONLY
        # honest liveness signal.
        liveness_path = ROOT / "data_cache" / "liveness.json"
        while True:
            _hb = {"ts": time.time(),
                   "when": time.strftime("%Y-%m-%dT%H:%M:%S"),
                   "pid": os.getpid()}
            try:
                liveness_path.parent.mkdir(exist_ok=True)
                liveness_path.write_text(json.dumps(_hb))
            except Exception:
                pass
            try:
            # DOLVERO: force-flat before the weekend (must have no positions
            # open over Saturday/Sunday). Close everything when the weekend
            # guard says no-trading.'''

new = '''    print(f"\\n=== LIVE (paper) {symbols} | equity=${risk.state.equity:,.0f} | lev={risk.leverage}x ===")
    # Heartbeat written EVERY loop iteration regardless of trade activity —
    # lets operators distinguish "alive & quiet" from "stale & hung" (Kotak
    # liveness.json pattern). Critical: the loop legitimately prints nothing
    # on idle bars (no signal/no guard-trigger), so liveness is the ONLY
    # honest liveness signal.
    liveness_path = ROOT / "data_cache" / "liveness.json"
    while True:
        _hb = {"ts": time.time(),
               "when": time.strftime("%Y-%m-%dT%H:%M:%S"),
               "pid": os.getpid()}
        try:
            liveness_path.parent.mkdir(exist_ok=True)
            liveness_path.write_text(json.dumps(_hb))
        except Exception:
            pass
        try:
            # DOLVERO: force-flat before the weekend (must have no positions
            # open over Saturday/Sunday). Close everything when the weekend
            # guard says no-trading.'''

assert old in s, "heartbeat block not found (indent varies?)"
s = s.replace(old, new)

# The body after `try:` now sits at deep indent from the patch mistake: the
# original loop body lines after the mangled try are at 12 spaces (they belong
# at 12 under the new while->try). Accept and validate.
open(p, "w", encoding="utf-8").write(s)
try:
    ast.parse(open(p, encoding="utf-8").read())
    print("SYNTAX OK")
except SyntaxError as e:
    print("SYNTAX ERROR:", e)
    # show offending lines
    for i, ln in enumerate(s.split("\n")[e.lineno-6:e.lineno+2], e.lineno-6):
        print(f"{i+1}| {ln}")