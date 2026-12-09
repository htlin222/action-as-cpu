#!/usr/bin/env bash
set -euo pipefail
python -m pip install -q 'edge-tts==7.4.2' 'Pillow==12.0.0' 'imageio-ffmpeg==0.6.0'
curl -fLsS --retry 3 --connect-timeout 10 --max-time 30 \
  'https://raw.githubusercontent.com/notofonts/noto-cjk/Sans2.004/Sans/OTF/TraditionalChinese/NotoSansCJKtc-Regular.otf' \
  -o NotoSansCJKtc-Regular.otf
