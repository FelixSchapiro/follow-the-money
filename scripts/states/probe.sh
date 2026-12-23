#!/usr/bin/env bash
# Third round: Minnesota link names and sizes; Connecticut datasets on its own portal; Massachusetts download host.
UA="follow-the-money probe (personal project)"
curl -sSL -A "$UA" --max-time 60 -o /tmp/mn.html "https://cfb.mn.gov/reports-and-data/self-help/data-downloads/campaign-finance/"
python3 - <<'PY'
import re, html
s = open('/tmp/mn.html', encoding='utf-8', errors='replace').read()
for m in re.finditer(r'<a[^>]+href="([^"]*\?download=[^"]*)"[^>]*>(.*?)</a>', s, re.S):
    print(m.group(1), '|', re.sub(r'\s+', ' ', html.unescape(re.sub('<[^>]+>', '', m.group(2)))).strip()[:120])
PY
for q in $(grep -oE '\?download=-?[0-9]+' /tmp/mn.html | sort -u | head -30); do
  curl -sSI -A "$UA" --max-time 60 "https://cfb.mn.gov/reports-and-data/self-help/data-downloads/campaign-finance/$q" | grep -iE "content-disposition|content-length" | tr -d '\r' | paste -sd' ' | sed "s|^|$q  |"
done
echo "=== CT catalog (own domain)"
curl -sS --max-time 60 "https://api.us.socrata.com/api/catalog/v1?domains=data.ct.gov&search_context=data.ct.gov&q=campaign&limit=20&only=dataset" | jq -r '.results[]? | .resource.id + "  " + .resource.name + "  updated " + (.resource.data_updated_at // "")' || true
for id in rjkp-yttg qxzj-vkn2; do echo "=== CT $id count"; curl -sS --max-time 60 "https://data.ct.gov/resource/$id.json?\$select=count(*)" || true; echo; curl -sS --max-time 60 "https://data.ct.gov/resource/$id.json?\$limit=1" | head -c 900; echo; done
echo "=== MA OCPF bundle"
curl -sSL -A "$UA" --max-time 60 https://www.ocpf.us/Data -o /tmp/ma.html; for js in $(grep -oE 'src="[^"]+\.js"' /tmp/ma.html | cut -d'"' -f2 | head -5); do curl -sSL -A "$UA" --max-time 60 "https://www.ocpf.us$js" | grep -oiE 'https?://[a-z0-9./_-]*(blob|download|data)[a-z0-9./_-]*' | sort -u | head -20; done
echo "=== IA iecdb"
curl -sSL -A "$UA" --max-time 60 -o /tmp/ia.html -w "status %{http_code}\n" "https://webapp.iecdb.iowa.gov/publicReports/searchable-database"; grep -oiE 'href="[^"]*(download|csv|zip|export)[^"]*"' /tmp/ia.html | head
true
