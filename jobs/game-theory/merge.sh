#!/usr/bin/env bash
set -euo pipefail
if ! command -v ffprobe >/dev/null; then
  sudo apt-get update -qq
  sudo apt-get install -y -qq ffmpeg
fi
exec python package.py "$@"
