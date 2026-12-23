#!/usr/bin/env bash
# Seventh round: look inside the newer single-page apps for a bulk download endpoint.
UA="follow-the-money probe (personal project)"
scan() { app=$1; echo "=== $app"; curl -sSL -A "$UA" --max-time 45 "$app/" -o /tmp/a.html -w "status %{http_code}\n"
  for js in $(grep -oE '(src|href)="[^"]+\.js[^"]*"' /tmp/a.html | cut -d'"' -f2); do case $js in http*) u=$js;; /*) u=$app$js;; *) u=$app/$js;; esac
    curl -sSL -A "$UA" --max-time 45 "$u" | grep -oiE '["'"'"'`][^"'"'"'`]{0,60}(datadownload|bulkdownload|DownloadData|GetDownload|export[A-Za-z]*Csv|csv[A-Za-z]*export|/api/[A-Za-z/]*(download|export)[A-Za-z/]*)[^"'"'"'`]{0,60}["'"'"'`]' | sort -u | head -12; done; }
scan https://login.cfis.sos.state.nm.us
scan https://cfrs.wvsos.gov
scan https://campaignfinance.wi.gov
scan https://sunshine.sos.idaho.gov
scan https://campaignfinance.vermont.gov
scan https://www.wycampaignfinance.gov
scan https://ethicsfiling.sc.gov
scan https://apps.tn.gov/tncamp
echo "=== UT"; curl -sSL -A "$UA" --max-time 45 https://disclosures.utah.gov/Search/AdvancedSearch | grep -oiE '(href|action)="[^"]*"' | grep -iE "download|export|csv|year" | head
echo "=== WV direct"; curl -sSIL -A "$UA" --max-time 45 https://cfrs.wvsos.gov/ | grep -iE "^HTTP|location" | tr -d '\r'
true
