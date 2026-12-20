#!/bin/bash
SSH="ssh -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=/tmp/ib_kh -p 2222 ibssh_5xr67gos6677w5hel3kgv6rjdi@ssh.instabox.sh"
TOTAL=1388
N=$($SSH "python3 -c \"
import json
t=0
for l in open('/data/render.ndjson'):
    try:
        d=json.loads(l)
        if d.get('event')=='frame': t=d['frame']
    except: pass
print(t)\"" 2>/dev/null)
PCT=$(( N * 100 / TOTAL ))
FR=$(python3 -c "print(f'frame {$N}/$TOTAL ({$PCT}%)')")
echo "$FR"
