#!/usr/bin/env bash
# Read the API's real rate-limit headers for our key (no record contents printed).
K="${FEC_API_KEY:-DEMO_KEY}"
[ "$K" = DEMO_KEY ] && echo "No FEC_API_KEY secret found" && exit 1
B=https://api.open.fec.gov/v1
for i in 1 2 3; do
  curl -sS -m 60 -D - -o body.json "$B/schedules/schedule_a/?contributor_state=VA&two_year_transaction_period=2024&per_page=100&api_key=$K" | grep -iE '^(HTTP|x-ratelimit|retry)' | tr -d '\r' | tr '\n' ' '; echo
done
python3 - <<'PY'
import json
d=json.load(open('body.json'))
r=d['results'][0]
print("fields:", sorted(k for k,v in r.items() if not isinstance(v,(dict,list))))
print("nested:", {k: sorted(v.keys()) if isinstance(v,dict) else type(v).__name__ for k,v in r.items() if isinstance(v,(dict,list))})
print("pagination:", d['pagination'])
PY
