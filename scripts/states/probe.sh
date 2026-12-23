#!/usr/bin/env bash
# Fifth round: every remaining state's campaign finance site, looking for bulk download links.
UA="follow-the-money probe (personal project)"
page() { echo "=== [$1] $2"; curl -sSL -A "$UA" --max-time 45 -o /tmp/p.html -w "status %{http_code} bytes %{size_download} final %{url_effective}\n" "$2" 2>&1 | tail -1
  grep -oiE 'href="[^"]*"' /tmp/p.html | grep -iE "download|\.zip|\.csv|\.txt|export|bulk|data" | sort -u | head -${3:-12}; }
page AL https://fcpa.alabamavotes.gov/PublicSite/DataDownload.aspx 60
page NE https://nadc-e.nebraska.gov/PublicSite/DataDownload.aspx 60
page OK https://guardian.ok.gov/PublicSite/DataDownload.aspx 60
page NM https://login.cfis.sos.state.nm.us/
page WV https://cfrs.wvsos.gov/
page UT https://disclosures.utah.gov/
page AZ https://seethemoney.az.gov/
page AR https://financial-disclosures.sos.arkansas.gov/
page DE https://cfrs.elections.delaware.gov/
page ID https://sunshine.sos.idaho.gov/
page KS https://ethics.kansas.gov/campaign-finance/
page KY https://secure.kentucky.gov/kref/publicsearch
page LA https://www.ethics.la.gov/CampaignFinanceSearch/
page MS https://cfportal.sos.ms.gov/online/portal/cf/page/cf-search/Portal.aspx
page MT https://cers-ext.mt.gov/CampaignTracker/dashboard
page NV https://www.nvsos.gov/sos/elections/campaign-finance
page NH https://cfs.sos.nh.gov/
page ND https://cf.sos.nd.gov/
page OR https://sos.oregon.gov/elections/Pages/orestar.aspx
page RI https://ricampaignfinance.com/RIPublic/Filings.aspx
page SC https://ethicsfiling.sc.gov/public/campaign-reports/reports
page SD https://sdsos.gov/elections-voting/campaign-finance/default.aspx
page TN https://apps.tn.gov/tncamp/
page VT https://campaignfinance.vermont.gov/
page WI https://cfis.wi.gov/
page WY https://www.wycampaignfinance.gov/
page DC https://efiling.ocf.dc.gov/
page NJ https://www.elec.nj.gov/; head -c 300 /tmp/p.html; echo
page AK https://aws.state.ak.us/ApocReports/
for id in jexd-xbcg 3maa-4fgr; do echo "=== HI $id"; curl -sS --max-time 45 "https://data.hawaii.gov/resource/$id.json?\$select=count(*)"; echo; curl -sS --max-time 45 "https://data.hawaii.gov/api/views/$id.json" | jq -r '.name, .rowsUpdatedAt' 2>/dev/null; done
echo "=== HI catalog"; curl -sS --max-time 45 "https://data.hawaii.gov/api/catalog/v1?q=campaign&limit=10" | jq -r '.results[]? | .resource.id + " " + .resource.name + " " + (.metadata.domain // "")' 2>/dev/null
echo "=== DC catalog"; curl -sS --max-time 45 "https://opendata.dc.gov/api/search/v1/collections/dataset/items?q=campaign%20finance&limit=10" | jq -r '.features[]?.properties.title' 2>/dev/null
true
