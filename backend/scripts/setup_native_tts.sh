#!/usr/bin/env bash
# Sets up native Nigerian TTS (YarnGPT2 + optional Meta MMS) on CPU. Zero cost.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m venv .venv
. .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt || true          # main app deps (some are optional)
pip install -r requirements-native-tts.txt
pip install --no-deps "outetts==0.2.3"
# Some networks block Hugging Face's Xet storage; plain downloads still work.
export HF_HUB_DISABLE_XET=1
python scripts/try_native_tts.py --lang yo --text "Ẹ káàárọ̀. Báwo ni?" --out /tmp/ip25_test.wav
echo "OK: listen to /tmp/ip25_test.wav"
