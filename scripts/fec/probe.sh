#!/usr/bin/env bash
# Size Virginia-related FEC data and read the API's rate-limit headers. Uses FEC_API_KEY if set, else DEMO_KEY.
K="${FEC_API_KEY:-DEMO_KEY}"
B=https://api.open.fec.gov/v1
hdr() { curl -sS -m 60 -D - -o body.json "$1&api_key=$K" | grep -iE '^(HTTP|x-ratelimit)' | tr -d '\r' | tr '\n' ' '; echo; }
cnt() { python3 -c "import json;d=json.load(open('body.json'));p=d.get('pagination',{});print(p.get('count'), p.get('last_indexes'))" 2>/dev/null || head -c 300 body.json; }
for cy in 2026 2024 2022 2020 2018 2010 2000 1990 1980; do
  echo "== Schedule A, contributor_state=VA, $cy"; hdr "$B/schedules/schedule_a/?contributor_state=VA&two_year_transaction_period=$cy&per_page=1"; cnt; sleep 4
done
echo "== Schedule A VA, 2024, individuals only, no memo"; hdr "$B/schedules/schedule_a/?contributor_state=VA&two_year_transaction_period=2024&is_individual=true&per_page=1"; cnt; sleep 4
echo "== committees state VA"; hdr "$B/committees/?state=VA&per_page=1"; cnt; sleep 4
echo "== candidates state VA"; hdr "$B/candidates/?state=VA&per_page=1"; cnt; sleep 4
echo "== Schedule B, recipient_state=VA, 2024"; hdr "$B/schedules/schedule_b/?recipient_state=VA&two_year_transaction_period=2024&per_page=1"; cnt; sleep 4
echo "== one page of 100 timing"; s=$(date +%s.%N); hdr "$B/schedules/schedule_a/?contributor_state=VA&two_year_transaction_period=2024&per_page=100"; e=$(date +%s.%N); echo "seconds $(echo "$e - $s" | bc)"; python3 -c "import json;d=json.load(open('body.json'));r=d['results'][0];print(sorted(r.keys()))"
