#!/usr/bin/env bash
set -euo pipefail
IN=$1; DIST=$2
python3 - "$IN" <<'P'
import json,os,sys
c=json.load(open('clips.json')); bad=[x['file'] for x in c if not os.path.exists(f"{sys.argv[1]}/{x['file']}")]
print(len(c),'clips,',len(bad),'missing'); sys.exit(bool(bad))
P
(cd "$IN" && zip -q -0 -r - . -i 'toefl_*.mp3') > "$DIST/toefl-tts.zip"
