#!/usr/bin/env bash
# Tenth round: West Virginia (same system as New Mexico, but its server sends an incomplete certificate chain) and Vermont's API base.
UA="follow-the-money probe (personal project)"
echo "=== WV chain"; echo | openssl s_client -connect cfrs.wvsos.gov:443 -servername cfrs.wvsos.gov 2>/dev/null | openssl x509 -noout -issuer -ext authorityInfoAccess 2>/dev/null
AIA=$(echo | openssl s_client -connect cfrs.wvsos.gov:443 -servername cfrs.wvsos.gov 2>/dev/null | openssl x509 -noout -ext authorityInfoAccess 2>/dev/null | grep -oE 'CA Issuers - URI:[^ ]+' | sed 's/CA Issuers - URI://')
echo "AIA: $AIA"
if [ -n "$AIA" ]; then curl -sS --max-time 30 "$AIA" -o /tmp/int.crt; (openssl x509 -inform DER -in /tmp/int.crt -out /tmp/int.pem 2>/dev/null || cp /tmp/int.crt /tmp/int.pem); openssl x509 -in /tmp/int.pem -noout -subject -issuer
  cat /etc/ssl/certs/ca-certificates.crt /tmp/int.pem > /tmp/bundle.pem
  curl -sS --cacert /tmp/bundle.pem --max-time 60 -A "$UA" "https://cfrs.wvsos.gov/api/DataDownload/GetCheckDatadownload?pageNumber=1&pageSize=500&sortDir=asc&sortedBy=ElectionYear" | head -c 1500; echo
fi
python3 - <<'PY'
import re, subprocess
ua = "follow-the-money probe (personal project)"
get = lambda u: subprocess.run(["curl", "-sSL", "-A", ua, "--max-time", "45", u], capture_output=True, text=True, errors="replace").stdout
app = "https://campaignfinance.vermont.gov"
h = get(app + "/")
for js in re.findall(r'src="([^"]+\.js)"', h):
    s = get(app + "/" + js.lstrip("/"))
    for m in sorted(set(re.findall(r'https?://[A-Za-z0-9.\-]+(?:/[A-Za-z0-9_\-/]*)?', s))):
        if "vermont" in m or "api" in m.lower(): print("VT url:", m)
    for p in ["GetExportPublicDownloadData)", "ExportPublicDownload", "public-download-data"]:
        for mm in list(re.finditer(re.escape(p), s))[:2]:
            print("VT ctx", p, ":", s[max(0, mm.start() - 600): mm.end() + 400].replace("\n", " "))
PY
true
