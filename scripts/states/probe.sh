# Look for bulk downloads in states that seemed to offer only a search page.
UA="va-follow-the-money/1.0 (personal open-data project)"
h() { printf '\n== %s\n' "$1"; curl -sSL -m 40 -A "$UA" -o /tmp/p.html -w '%{http_code} %{size_download} %{url_effective}\n' "$1"; }
echo "--- Iowa open data"; curl -sS -m 40 "https://data.iowa.gov/api/catalog/v1?q=campaign&limit=20" | python3 -c "import json,sys;d=json.load(sys.stdin);[print(r['resource']['id'],'|',r['resource']['name'],'|',r['resource'].get('data_updated_at')) for r in d['results']]"
echo "--- Massachusetts OCPF"; h "https://www.ocpf.us/Data"; grep -oiE 'href="[^"]*(download|\.zip|\.txt|\.csv)[^"]*"' /tmp/p.html | sort -u | head -30
echo "--- Missouri MEC"; h "https://mec.mo.gov/MEC/Campaign_Finance/CF_ContrCSV.aspx"; grep -oiE '(option value="[^"]*"|csv|download)[^<]{0,60}' /tmp/p.html | head -20
echo "--- Wisconsin"; h "https://cfis.wi.gov/Public/Registration.aspx?page=ReceiptList"; grep -oiE '(export|download|csv)[^<]{0,60}' /tmp/p.html | head
echo "--- Arizona"; h "https://seethemoney.az.gov/"; grep -oiE '(export|download|csv)[^<]{0,60}' /tmp/p.html | head
echo "--- Tennessee"; h "https://apps.tn.gov/tncamp/public/cesearch.htm"; grep -oiE '(export|download|csv)[^<]{0,60}' /tmp/p.html | head
echo "--- Oregon"; h "https://secure.sos.state.or.us/orestar/gotoPublicTransactionSearch.do"; grep -oiE '(export|download|csv|xls)[^<]{0,60}' /tmp/p.html | head
echo "--- Kentucky"; h "https://secure.kentucky.gov/kref/publicsearch/AllContributors"; grep -oiE '(export|download|csv)[^<]{0,60}' /tmp/p.html | head
echo "--- Louisiana"; h "https://www.ethics.la.gov/CampaignFinanceSearch/SearchEfilingContributors.aspx"; grep -oiE '(export|download|csv)[^<]{0,60}' /tmp/p.html | head
echo "--- South Carolina"; h "https://ethicsfiling.sc.gov/public/campaign-reports/contributions"; grep -oiE '(export|download|csv)[^<]{0,60}' /tmp/p.html | head
echo "--- Kansas"; h "https://kssos.org/elections/cfr_viewer/cfr_examiner_contribution.aspx"; grep -oiE '(export|download|csv)[^<]{0,60}' /tmp/p.html | head
echo "--- Utah"; h "https://disclosures.utah.gov/Search/AdvancedSearch"; grep -oiE '(export|download|csv)[^<]{0,60}' /tmp/p.html | head
echo "--- Arkansas"; h "https://financial-disclosures.sos.arkansas.gov/index.html#/dataDownload"; grep -oiE '(export|download|csv)[^<]{0,60}' /tmp/p.html | head
echo "--- Delaware"; h "https://cfrs.elections.delaware.gov/Public/ViewReceipts"; grep -oiE '(export|download|csv)[^<]{0,60}' /tmp/p.html | head
echo "--- Montana"; h "https://cers-ext.mt.gov/CampaignTracker/public/search"; grep -oiE '(export|download|csv)[^<]{0,60}' /tmp/p.html | head
echo "--- Idaho"; h "https://sunshine.sos.idaho.gov/"; grep -oiE '(export|download|csv)[^<]{0,60}' /tmp/p.html | head
echo "--- Rhode Island"; h "https://ricampaignfinance.com/RIPublic/Filings.aspx"; grep -oiE '(export|download|csv)[^<]{0,60}' /tmp/p.html | head
echo "--- Maryland"; h "https://campaignfinance.maryland.gov/Public/ViewReceipts"; grep -oiE '(export|download|csv)[^<]{0,60}' /tmp/p.html | head
echo "--- DC"; h "https://efiling.ocf.dc.gov/ContributionExpenditure"; grep -oiE '(export|download|csv)[^<]{0,60}' /tmp/p.html | head
