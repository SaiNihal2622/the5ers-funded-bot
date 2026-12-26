import ast

p = "main.py"
lines = open(p, encoding="utf-8").read().split("\n")

# Find the `else:` at line 123 (index 122) that follows the survival gate,
# and indent its body one more level (24 -> 28 spaces) until the block ends.
# The block ends at the line that dedents back to the `if can and broker...` level (16 spaces).
start = None
for i, ln in enumerate(lines):
    if ln.strip() == "else:" and i > 0 and "survival_mode" in lines[i - 1]:
        start = i
        break
assert start is not None, "else: after survival not found"

# indent the body: lines after `else:` that are more indented than the `if can` (16) get +4
base_indent = 16  # the `if can and broker.open_count` level
for i in range(start + 1, len(lines)):
    ln = lines[i]
    stripped = ln.lstrip(" ")
    indent = len(ln) - len(stripped)
    if stripped and indent <= base_indent:
        break  # end of the else block
    if stripped:
        lines[i] = " " * (indent + 4) + stripped

open(p, "w", encoding="utf-8").write("\n".join(lines))
ast.parse(open(p, encoding="utf-8").read())
print("else body re-indented, SYNTAX OK")