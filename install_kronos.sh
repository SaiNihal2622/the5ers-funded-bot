#!/usr/bin/env bash
# Install Kronos + torch (CPU) in a dedicated venv so it never touches fundbrain's clean env.
set -u
mkdir -p /root/jarvis-bots/kronos-env
cd /root/jarvis-bots/kronos-env

echo "=== 1. create venv ==="
python3 -m venv .venv || exit 1
. .venv/bin/activate

echo "=== 2. install torch CPU ==="
pip install --no-cache-dir --timeout=120 --retries=10 --index-url https://pypi.tuna.tsinghua.edu.cn/simple \
  torch --index-url https://download.pytorch.org/whl/cpu 2>&1 | tail -2 || \
pip install --no-cache-dir --timeout=120 --retries=10 torch 2>&1 | tail -2
python -c "import torch;print('torch',torch.__version__,'cpu_ok')" 2>&1 | tail -1

echo "=== 3. clone the kronos model package ==="
[ -d kronos-model ] || git clone --depth 1 https://github.com/ShiYu-Coder/Kronos kronos-model 2>&1 | tail -2
ls kronos-model/model/*.py 2>/dev/null | head

echo "=== 4. install hf + numpy/pandas ==="
pip install --no-cache-dir --timeout=120 --retries=10 --index-url https://pypi.tuna.tsinghua.edu.cn/simple \
  huggingface_hub numpy pandas pyyaml 2>&1 | tail -1

echo "=== 5. test import of kronos model package ==="
cd kronos-model && python -c "from model import Kronos, KronosTokenizer, KronosPredictor; print('kronos imports OK')" 2>&1 | tail -3
echo "DONE"
