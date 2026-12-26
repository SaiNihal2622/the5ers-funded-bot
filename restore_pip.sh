#!/usr/bin/env bash
# Restore pip into the fundbrain venv (was corrupted/removed) and reinstall
# core packages reliably from the mirror.
set -u
cd /root/jarvis-bots/fundbrain

echo "=== ensure python itself is stable (5x import test) ==="
for i in 1 2 3 4 5; do
  .venv/bin/python -c "import sqlite3,json; pass" 2>/dev/null && echo -n "$i." || { echo "FAIL run $i"; exit 1; }
done
echo " python stable"

echo "=== reinstall pip via get-pip (from mirror-safe source) ==="
curl -fsSL https://bootstrap.pypa.io/get-pip.py -o /tmp/get-pip.py 2>&1 | tail -1 \
  && .venv/bin/python /tmp/get-pip.py --no-warn-script-location 2>&1 | tail -3

echo "=== pip now? ==="
.venv/bin/pip --version 2>&1 | head -1

echo "=== reinstall core pkgs (mirror) ==="
.venv/bin/pip install --no-cache-dir --force-reinstall --timeout=120 --retries=15 \
  --index-url https://pypi.tuna.tsinghua.edu.cn/simple pandas numpy pyyaml 2>&1 | tail -3

echo "=== verify imports ==="
.venv/bin/python -c "import numpy, pandas, yaml; print('numpy', numpy.__version__, 'pandas', pandas.__version__)" 2>&1 | tail -1

echo "DONE"
