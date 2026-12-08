#!/usr/bin/env bash
# merge.sh INDIR DISTDIR — add labels and captions, encode the MP4, export a few stills.
set -euo pipefail
IN=$1; DIST=$2
sudo apt-get update -qq && sudo apt-get install -y -qq fonts-noto-cjk > /dev/null
pip install -q pillow numpy imageio-ffmpeg
NF=$(python3 -c "from data import NF; print(NF)")
test "$(ls "$IN"/f*.png | wc -l)" -eq "$NF"
test "$(ls "$IN"/f*.json | wc -l)" -eq "$NF"
python3 post.py "$IN" "$DIST/gaixia_1080p.mp4"
python3 post.py "$IN" --test 400,1000,1230,2010
for i in 0400 1000 1230 2010; do mv "$IN/comp_$i.jpg" "$DIST/still_$i.jpg"; done
