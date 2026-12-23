#!/usr/bin/env bash
# Twelfth round: Vermont's public download service, trying the parameter values its form likely sends.
python3 - <<'PY'
import subprocess, json, re
ua = "follow-the-money probe (personal project)"
def post(path, body):
    r = subprocess.run(["curl", "-sS", "-X", "POST", "-A", ua, "--max-time", "120", "-H", "Content-Type: application/json", "-d", json.dumps(body),
                        "-w", " [%{http_code} %{content_type} %{size_download}]", f"https://api.campaignfinance.vermont.gov/api/{path}"], capture_output=True, text=True, errors="replace")
    return r.stdout
app = "https://campaignfinance.vermont.gov"
get = lambda u: subprocess.run(["curl", "-sSL", "-A", ua, "--max-time", "60", u], capture_output=True, text=True, errors="replace").stdout
h = get(app + "/")
for js in re.findall(r'src="([^"]+\.js)"', h):
    s = get(app + "/" + js.lstrip("/"))
    for p in ["TransactionTypeCode", "FilingYear:"]:
        for mm in list(re.finditer(re.escape(p), s))[:3]:
            print("VT ctx", p, ":", s[max(0, mm.start() - 500): mm.end() + 300].replace("\n", " "), "\n")
for ty in ["CSV", "csv", "Excel"]:
    for code in ["CON", "EXP", "C", "E", "Contribution", "Expenditure", "ALL"]:
        out = post("ExportData/GetExportPublicDownloadData", {"Type": ty, "FilingYear": 2024, "TransactionTypeCode": code})
        print(ty, code, out[:300].replace("\n", " "), out[-60:])
PY
true
