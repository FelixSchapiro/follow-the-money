#!/usr/bin/env bash
# Check which states publish complete campaign finance downloads. Prints status, size and any data-file links.
UA="follow-the-money probe (personal project)"
probe() {
  local name="$1" url="$2"
  echo "=== $name  $url"
  curl -sSL -A "$UA" -o /tmp/p.html -w "status %{http_code} type %{content_type} bytes %{size_download} final %{url_effective}\n" --max-time 60 -r 0-3000000 "$url" || echo "fetch failed"
  file /tmp/p.html | cut -c1-120
  grep -oiE '(href|src)="[^"]+\.(zip|csv|txt|tsv|xlsx?)[^"]*"' /tmp/p.html | sort -u | head -40
  grep -oiE 'https?://[^"<> ]+\.(zip|csv|txt|tsv)' /tmp/p.html | sort -u | head -20
}
head_only() { echo "=== HEAD $1"; curl -sSIL -A "$UA" --max-time 60 "$1" | grep -iE "^(HTTP|content-length|last-modified|content-type)" ; }
head_only "https://campaignfinance.cdn.sos.ca.gov/dbwebexport.zip"
probe "CA raw data page" "https://www.sos.ca.gov/campaign-lobbying/cal-access-resources/raw-data-campaign-finance-and-lobbying-activity"
probe "OH SOS FTP page" "https://www6.ohiosos.gov/ords/f?p=CFDISCLOSURE:73:::NO:RP::"
probe "OH SOS campaign finance" "https://www.ohiosos.gov/campaign-finance/search/"
probe "MI dumpall" "https://miboecfr.nictusa.com/cfr/dumpall/cfrdetail/"
probe "MI SOS data" "https://www.michigan.gov/sos/elections/disclosure/cfr/campaign-finance-reporting-data"
probe "MN CFB downloads" "https://cfb.mn.gov/reports-and-data/self-help/data-downloads/campaign-finance/"
probe "MA OCPF data" "https://www.ocpf.us/Data"
probe "MO MEC data" "https://mec.mo.gov/MEC/Campaign_Finance/CF_ContrCand.aspx"
for q in "SEEC campaign" "campaign contributions"; do
  echo "=== CT socrata: $q"; curl -sS --max-time 60 "https://data.ct.gov/api/catalog/v1?q=$(echo $q | sed 's/ /%20/g')&domains=data.ct.gov&limit=8" | jq -r '.results[] | .resource.id + "  " + .resource.name + "  updated " + .resource.data_updated_at' 2>/dev/null
done
echo "=== IA socrata"; curl -sS --max-time 60 "https://api.us.socrata.com/api/catalog/v1?q=campaign%20contributions&domains=data.iowa.gov&limit=8" | jq -r '.results[] | .resource.id + "  " + .resource.name + "  updated " + .resource.data_updated_at' 2>/dev/null
for id in smfg-ds7h 3adi-mht4; do echo "=== IA count $id"; curl -sS --max-time 60 "https://data.iowa.gov/resource/$id.json?\$select=count(*)"; echo; done
