#!/usr/bin/env bash
# Cleanly rebuild the fundbrain venv packages (fix: corrupt pandas/numpy/etc
# from flaky pip installs causing ld.so segfaults + SQLITE_CORRUPT).
set -u
cd /root/jarvis-bots/fundbrain
echo "=== 1. verify system python (source of venv) is good ==="
/usr/bin/python3 -c "import sys; print('sys py', sys.version.split()[0])" || exit 1

echo "=== 2. pip list (current corrupt set) ==="
.venv/bin/pip list 2>/dev/null | grep -iE "pandas|numpy|yaml|scipy|scikit|httpx|requests|pytz" || true

echo "=== 3. force-reeinstall core packages from tsinghua mirror (reliable) ==="
.venv/bin/pip install --no-cache-dir --force-reinstall --timeout=120 --retries=15 \
  --index-url https://pypi.tuna.tsinghua.edu.cn/simple \
  pandas numpy pyyaml 2>&1 | tail -4

echo "=== 4. verify imports now ==="
.venv/bin/python -c "import numpy, pandas, yaml; print('fuck: numpy', numpy.__version__, '| pandas', pandas.__version__)" 2>&1 | tail -2

echo "=== 5. verify bot modules import ==="
.venv/bin/python -c "import sys; sys.path.insert(0,'.'); from data import fetch_klines; from strategy import TrendStrategy; from brain import decide; print('bot modules OK')" 2>&1 | tail -2
echo "DONE"
