#!/usr/bin/env bash
# Sixth round: follow up the states that showed a possible download.
UA="follow-the-money probe (personal project)"
page() { echo "=== [$1] $2"; curl -sSL -A "$UA" --max-time 45 -o /tmp/p.html -w "status %{http_code} bytes %{size_download} final %{url_effective}\n" "$2" 2>&1 | tail -1
  grep -oiE 'href="[^"]*"' /tmp/p.html | grep -iE "${4:-download|\.zip|\.csv|\.txt|export|bulk}" | sort -u | head -${3:-15}; }
hd() { printf "%s  " "$1"; curl -sSIL -A "$UA" --max-time 30 "$1" | grep -iE "^(HTTP|content-length)" | tr -d '\r' | paste -sd' '; }
for st in NE:nadc-e.nebraska.gov OK:guardian.ok.gov; do h=${st#*:}; echo "=== ${st%%:*} yearly files"
  for y in 2000 2005 2010 2015 2018 2020 2021 2022; do for k in ContributionLoanExtract ExpenditureExtract; do hd "https://$h/PublicSite/Docs/BulkDataDownloads/${y}_$k.csv.zip"; done; done; done
page LA https://ethics.la.gov/CampFinanLeadersDownload.aspx 30
page LA2 https://www.ethics.la.gov/CampaignFinanceSearch/ 40 'href="[^"]*(\.aspx|Download|download)[^"]*"'
echo "=== OR catalog"; curl -sS --max-time 45 "https://api.us.socrata.com/api/catalog/v1?domains=data.oregon.gov&search_context=data.oregon.gov&q=campaign&limit=15&only=dataset" | jq -r '.results[]? | .resource.id + "  " + .resource.name + "  updated " + (.resource.data_updated_at // "")' || true
page WI https://campaignfinance.wi.gov/browse-data 30 'href="[^"]*"'
page DC https://efiling.ocf.dc.gov/DataDownload 30 'href="[^"]*"'
page NJ https://www.elec.nj.gov/publicinformation/searchdatabase.htm 40 'href="[^"]*"'
page NJ2 https://www.elec.nj.gov/pay2play/quickdownload.html 20
page HI https://hicscdata.hawaii.gov/ 20 'href="[^"]*"'
echo "=== HI ckan"; curl -sS --max-time 45 "https://opendata.hawaii.gov/api/3/action/package_search?q=campaign%20contributions&rows=10" | jq -r '.result.results[]? | .name + "  " + (.resources|map(.url)|join(" "))' 2>/dev/null | cut -c1-300
page UT https://disclosures.utah.gov/Search/AdvancedSearch 20
page VT https://campaignfinance.vermont.gov/ 30 'href="[^"]*"'
page DE https://cfrs.elections.delaware.gov/ 40 'href="/[^"]*"'
page KS https://kpdc.kansas.gov/campaign-finance/ 30 'href="[^"]*(data|download|search|view)[^"]*"'
for app in https://login.cfis.sos.state.nm.us https://seethemoney.az.gov https://sunshine.sos.idaho.gov; do echo "=== JS $app"; curl -sSL -A "$UA" --max-time 45 "$app" -o /tmp/a.html; for js in $(grep -oE 'src="[^"]+\.js[^"]*"' /tmp/a.html | cut -d'"' -f2 | head -8); do case $js in http*) u=$js;; /*) u=$app$js;; *) u=$app/$js;; esac; curl -sSL -A "$UA" --max-time 45 "$u" | grep -oiE '"[^"]{0,80}(download|export|bulk)[^"]{0,80}"' | sort -u | head -8; done; done
true
