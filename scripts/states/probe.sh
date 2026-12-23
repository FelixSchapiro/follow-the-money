#!/usr/bin/env bash
# Second round: find the download files on the pages that answered.
UA="follow-the-money probe (personal project)"
page() { echo "=== $1"; curl -sSL -A "$UA" --max-time 60 -o /tmp/p.html -w "status %{http_code} final %{url_effective}\n" "$1"; grep -oiE 'href="[^"]*"' /tmp/p.html | grep -iE "download|data|\.zip|\.csv|\.txt|export|file" | sort -u | head -60; }
page "https://cfb.mn.gov/reports-and-data/self-help/data-downloads/campaign-finance/"
page "https://www.ocpf.us/Data"; head -c 700 /tmp/p.html; echo
page "https://www.ocpf.us/Home/Data"
page "https://cfrsearch.nictusa.com/"
page "https://www.michigan.gov/sos/elections/disclosure"
page "https://mec.mo.gov/MEC/Campaign_Finance/CF_Data.aspx"
page "https://mec.mo.gov/MEC/Default.aspx"
page "https://seec.ct.gov/Portal/data/"
page "https://ethics.iowa.gov/campaign-finance"
for dom in data.ct.gov data.iowa.gov; do echo "=== catalog $dom"; curl -sS --max-time 60 "https://$dom/api/catalog/v1?q=campaign&limit=15&only=dataset" | jq -r '.results[]? | .resource.id + "  " + .resource.name + "  rows? updated " + (.resource.data_updated_at // "")' ; done
