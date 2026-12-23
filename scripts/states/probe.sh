#!/usr/bin/env bash
# Eleventh round: how Vermont's site calls its public data download.
python3 - <<'PY'
import re, subprocess, json
ua = "follow-the-money probe (personal project)"
get = lambda u: subprocess.run(["curl", "-sSL", "-A", ua, "--max-time", "60", u], capture_output=True, text=True, errors="replace").stdout
app = "https://campaignfinance.vermont.gov"
h = get(app + "/")
for js in re.findall(r'src="([^"]+\.js)"', h):
    s = get(app + "/" + js.lstrip("/"))
    for p in [".GetExportPublicDownloadData", "DownloadZipFile,", ".DownloadZipFile"]:
        for mm in list(re.finditer(re.escape(p), s))[:3]:
            print("VT ctx", js, p, ":", s[max(0, mm.start() - 900): mm.end() + 500].replace("\n", " "), "\n")
for path in ["ExportData/GetExportPublicDownloadData", "PublicLookup/GetPublicTransactionElectionYearLookup"]:
    for m in ["GET", "POST"]:
        r = subprocess.run(["curl", "-sS", "-X", m, "-A", ua, "--max-time", "60", "-H", "Content-Type: application/json", "-d", "{}" if m == "POST" else "",
                            "-w", " [%{http_code}]", f"https://api.campaignfinance.vermont.gov/api/{path}"], capture_output=True, text=True)
        print(m, path, r.stdout[:600])
PY
true
