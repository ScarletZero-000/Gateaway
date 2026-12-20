#!/bin/bash
# Progress report for a remote am-render run (reads --log-file ndjson over SSH).
# Edit SSH line + TOTAL (total frames) + ndjson path per render.
SSH="ssh -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=/tmp/ib_kh -p 2222 USER@ssh.instabox.sh"
TOTAL=1388
LOG=/data/render.ndjson
N=$($SSH "python3 -c \"
import json
for l in open('$LOG'):
    try:
        d=json.loads(l)
        if d.get('event')=='frame': t=d['frame']
    except: pass
print(t)\"" 2>/dev/null)
[ -z "$N" ] && exit 0
PCT=$(( N * 100 / TOTAL ))
if [ "$PCT" -ge 100 ]; then
  echo "RENDER SELESAI: $N/$TOTAL frame (100%)"
  exit 0
fi
LAST=$(( PCT / 10 * 10 ))
MARK=/tmp/am-progress-mark
PREV=$(cat $MARK 2>/dev/null || echo 0)
if [ "$LAST" -gt "$PREV" ]; then
  echo $LAST > $MARK
  echo "PROGRESS ${LAST}% — frame $N/$TOTAL"
fi
