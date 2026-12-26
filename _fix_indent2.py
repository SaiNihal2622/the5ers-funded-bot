import ast

p = "main.py"
lines = open(p, encoding="utf-8").read().split("\n")

# The `else:` at line 123 (index 122) follows `if surv:` (line 121).
# Find the else that is the survival-gate else (preceded by `if surv:`).
start = None
for i, ln in enumerate(lines):
    if ln.strip() == "else:" and i >= 2 and "if surv:" in lines[i - 1]:
        start = i
        break
assert start is not None, "survival else not found"

# indent the body: lines after `else:` that are more indented than the `if can` (16) get +4
base_indent = 16
for i in range(start + 1, len(lines)):
    ln = lines[i]
    stripped = ln.lstrip(" ")
    indent = len(ln) - len(stripped)
    if stripped and indent <= base_indent:
        break
    if stripped:
        lines[i] = " " * (indent + 4) + stripped

open(p, "w", encoding="utf-8").write("\n".join(lines))
ast.parse(open(p, encoding="utf-8").read())
print("else body re-indented, SYNTAX OK")