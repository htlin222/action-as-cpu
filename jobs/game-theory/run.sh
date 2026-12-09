#!/usr/bin/env bash
set -euo pipefail
mapfile -t reuse_plan < reuse.txt
exec python render.py "${reuse_plan[$(($1 + 1))]}" "${reuse_plan[0]}" "$3"
