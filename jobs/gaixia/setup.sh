#!/usr/bin/env bash
# setup.sh — Blender as a Python module (Cycles CPU), CJK fonts for the banners.
set -euo pipefail
sudo apt-get update -qq
sudo apt-get install -y -qq fonts-noto-cjk libxrender1 libxi6 libxkbcommon0 libsm6 libxxf86vm1 libxfixes3 libgl1 libegl1 > /dev/null
pip install -q bpy==5.3.1 numpy scipy pillow
