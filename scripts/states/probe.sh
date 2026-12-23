#!/usr/bin/env bash
# Fourth round: New Jersey, Indiana, Hawaii, Maine, Alaska, Florida.
UA="follow-the-money probe (personal project)"
page() { echo "=== $1"; curl -sSL -A "$UA" --max-time 60 -o /tmp/p.html -w "status %{http_code} bytes %{size_download} final %{url_effective}\n" "$1"; grep -oiE 'href="[^"]*"' /tmp/p.html | grep -iE "download|\.zip|\.csv|\.txt|export|bulk|data" | sort -u | head -40; }
hd() { echo "=== HEAD $1"; curl -sSIL -A "$UA" --max-time 60 "$1" | grep -iE "^(HTTP|content-length|last-modified|content-type)" | tr -d '\r'; }
page "https://campaignfinance.in.gov/PublicSite/Reporting/DataDownload.aspx"
hd "https://campaignfinance.in.gov/PublicSite/Docs/BulkDataDownloads/2024_ContributionData.csv.zip"
hd "https://campaignfinance.in.gov/PublicSite/Docs/BulkDataDownloads/2024_ExpenditureData.csv.zip"
page "https://www.elec.nj.gov/publicinformation/searchdatabase.htm"
page "https://www.elec.nj.gov/"
echo "=== HI socrata"; curl -sS --max-time 60 "https://api.us.socrata.com/api/catalog/v1?domains=data.hawaii.gov&search_context=data.hawaii.gov&q=campaign&limit=15&only=dataset" | jq -r '.results[]? | .resource.id + "  " + .resource.name + "  updated " + (.resource.data_updated_at // "")' || true
page "https://mainecampaignfinance.com/"
page "https://www.maine.gov/ethics/campaign-finance"
page "https://aws.state.ak.us/ApocReports/CampaignDisclosure/CDIncome.aspx"
page "https://dos.elections.myflorida.com/campaign-finance/contributions/"
page "https://dos.fl.gov/elections/candidates-committees/campaign-finance/"
true
