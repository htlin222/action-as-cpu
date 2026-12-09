#!/usr/bin/env bash
set -euo pipefail
cache_dir=$(mktemp -d)
trap 'rm -rf "$cache_dir"' EXIT
gh run download 48374660637 --repo "$GITHUB_REPOSITORY" --pattern 'shard-*' --dir "$cache_dir"
for asset in "$cache_dir"/shard-*/lesson-*; do
  target="$1/${asset##*/}"
  if [ ! -e "$target" ]; then cp "$asset" "$target"; fi
done
if ! command -v ffprobe >/dev/null; then
  sudo apt-get update -qq
  sudo apt-get install -y -qq ffmpeg
fi
exec python package.py "$@"
