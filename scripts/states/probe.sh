#!/usr/bin/env bash
# Eighth round: read how New Mexico's and Vermont's data download pages call their servers.
UA="follow-the-money probe (personal project)"
ctx() { app=$1; pat=$2; curl -sSL -A "$UA" --max-time 45 "$app/" -o /tmp/a.html
  for js in $(grep -oE '(src|href)="[^"]+\.js[^"]*"' /tmp/a.html | cut -d'"' -f2); do case $js in http*) u=$js;; /*) u=$app$js;; *) u=$app/$js;; esac
    curl -sSL -A "$UA" --max-time 45 "$u" | grep -oE ".{0,400}$pat.{0,500}" | head -4; done; }
echo "=== NM partial"; curl -sSL -A "$UA" --max-time 45 https://login.cfis.sos.state.nm.us/modules/partials/public/dataDownload.html | sed 's/<[^>]*>/ /g' | tr -s ' \n' | head -c 3000; echo
echo "=== NM js"; ctx https://login.cfis.sos.state.nm.us "GetCSVDownloadReport"
echo "=== NM js2"; ctx https://login.cfis.sos.state.nm.us "dataDownloadController"
echo "=== VT js"; ctx https://campaignfinance.vermont.gov "GetExportPublicDownloadData"
echo "=== VT js2"; ctx https://campaignfinance.vermont.gov "PublicDownLoadDataSearch"
true
