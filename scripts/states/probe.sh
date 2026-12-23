#!/usr/bin/env bash
# Eighth round (again): read how New Mexico's and Vermont's data download pages call their servers.
UA="follow-the-money probe (personal project)"
cat > /tmp/ctx.py <<'PY'
import re, sys, subprocess
app, pats = sys.argv[1], sys.argv[2:]
ua = "follow-the-money probe (personal project)"
get = lambda u: subprocess.run(["curl", "-sSL", "-A", ua, "--max-time", "45", u], capture_output=True, text=True, errors="replace").stdout
h = get(app + "/")
for js in re.findall(r'(?:src|href)="([^"]+\.js[^"]*)"', h):
    u = js if js.startswith("http") else (app + js if js.startswith("/") else app + "/" + js)
    s = get(u)
    for p in pats:
        for m in list(re.finditer(re.escape(p), s))[:3]:
            print("--", js[-40:], p, ":", s[max(0, m.start() - 500): m.end() + 600].replace("\n", " "))
PY
echo "=== NM js"; timeout 300 python3 /tmp/ctx.py https://login.cfis.sos.state.nm.us "DataDownload/" "baseUrl ="
echo "=== VT js"; timeout 300 python3 /tmp/ctx.py https://campaignfinance.vermont.gov "GetExportPublicDownloadData)" "GetExportPublicDownloadData," "apiUrl:" "baseUrl:"
true
