#!/usr/bin/env bash
# Check API parameters for the second-phase streams (counts only).
K="${FEC_API_KEY:?}"
B=https://api.open.fec.gov/v1
c() { curl -sS -m 90 -o body.json -w '%{http_code}' "$B/$1&api_key=$K"; echo -n " "; python3 -c "import json;d=json.load(open('body.json'));p=d.get('pagination',{});print(p.get('count'), list((p.get('last_indexes') or {}).keys()), (d.get('message') or '')[:200])" 2>/dev/null || head -c 200 body.json; echo; sleep 3; }
echo "committees VA:"; c "committees/?state=VA&per_page=100"
python3 -c "import json;d=json.load(open('body.json'));print([ (r['committee_id'], r.get('committee_type'), len(r.get('cycles') or [])) for r in d['results'][:5]])"
ids=$(python3 -c "import json;d=json.load(open('body.json'));print('&'.join('committee_id='+r['committee_id'] for r in d['results'][:10]))")
echo "A by 10 committees 2024:"; c "schedules/schedule_a/?$ids&two_year_transaction_period=2024&per_page=1"
echo "B by 10 committees 2024:"; c "schedules/schedule_b/?$ids&two_year_transaction_period=2024&per_page=1"
echo "B recipient_state VA 2024:"; c "schedules/schedule_b/?recipient_state=VA&two_year_transaction_period=2024&per_page=1"
echo "E candidate_office_state VA:"; c "schedules/schedule_e/?candidate_office_state=VA&per_page=1"
echo "E support state VA 2024 cycle:"; c "schedules/schedule_e/?candidate_office_state=VA&cycle=2024&per_page=1"
echo "candidates VA:"; c "candidates/?state=VA&per_page=1"
