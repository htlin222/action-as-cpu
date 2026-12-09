#!/usr/bin/env bash
set -euo pipefail
python -m pip install -q 'edge-tts==7.4.2' 'Pillow==12.0.0'
if ! command -v ffmpeg >/dev/null || ! fc-list :lang=zh-tw | grep 'Noto Sans CJK' >/dev/null; then
  sudo apt-get update -qq
  sudo apt-get install -y -qq ffmpeg fonts-noto-cjk
fi
