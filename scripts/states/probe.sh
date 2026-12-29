# Look for campaign finance datasets on state open-data portals (Socrata catalog API, no key needed to search).
for d in data.iowa.gov data.ny.gov data.ct.gov opendata.maryland.gov data.ohio.gov data.delaware.gov data.wa.gov data.texas.gov data.illinois.gov data.oregon.gov data.vermont.gov data.nj.gov data.cityofnewyork.us data.ok.gov data.hawaii.gov data.colorado.gov data.mo.gov data.kc.mo.us data.pa.gov data.virginia.gov data.ca.gov data.michigan.gov data.nola.gov data.wa.gov; do
  echo "== $d"
  curl -sS -m 40 "https://api.us.socrata.com/api/catalog/v1?domains=$d&q=campaign%20contributions&limit=8" | python3 -c "
import json,sys
try:
  d=json.load(sys.stdin)
  for r in d.get('results',[]):
    x=r['resource']; print('  ',x['id'],'|',x['name'][:70],'|',(x.get('data_updated_at') or '')[:10],'|',x.get('page_views',{}).get('page_views_total',''))
except Exception as e: print('  error',e)"
done
echo "== FollowTheMoney / OpenSecrets API"; curl -sS -m 30 -o /dev/null -w '%{http_code} %{url_effective}\n' -L "https://api.followthemoney.org/?mode=json"
curl -sS -m 30 -o /tmp/ftm.html -w '%{http_code}\n' -L "https://www.followthemoney.org/our-data/apis"; grep -oiE '(api[^<]{0,80})' /tmp/ftm.html | head -5
