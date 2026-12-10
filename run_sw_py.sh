#!/usr/bin/env bash
set -euo pipefail
SCRIPT_IN="$1"
TIMEOUT="${2:-180}"
Q="/mnt/d/swd-mcp/bridge_queue"
ID="job_$(date +%s%N)_$$"
python3 - "$SCRIPT_IN" "$TIMEOUT" "$Q/$ID.req.json" << 'PYEOF'
import json, re, sys
p = sys.argv[1]
m = re.match(r'^/mnt/([a-zA-Z])/(.*)$', p)
if m:
    p = f"{m.group(1).upper()}:\\" + m.group(2).replace("/", "\\")
else:
    p = p.replace("/", "\\")
with open(sys.argv[3], "w", encoding="utf-8") as f:
    json.dump({"script_path": p, "timeout_sec": int(sys.argv[2])}, f)
PYEOF
RESP="$Q/$ID.resp.json"
DEADLINE=$(( $(date +%s) + TIMEOUT + 15 ))
while [ ! -f "$RESP" ]; do
    if [ "$(date +%s)" -ge "$DEADLINE" ]; then
        echo '{"status":"timeout","message":"bridge_queue timed out"}'
        exit 1
    fi
    sleep 0.2
done
cat "$RESP"
rm -f "$RESP"