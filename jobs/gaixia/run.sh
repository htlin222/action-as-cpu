#!/usr/bin/env bash
# run.sh SHARD SHARDS OUTDIR — path-trace every frame i with i % SHARDS == SHARD at 1920x1080.
set -euo pipefail
python3 work.py --shard "$1" --of "$2" --out "$3" --samples 32
