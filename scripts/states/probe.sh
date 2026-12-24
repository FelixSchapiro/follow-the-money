pip install -q playwright requests && python3 -m playwright install --with-deps chromium >/dev/null
python3 scripts/states/mi_list.py > /tmp/mi.json; python3 -c "import json;d=json.load(open('/tmp/mi.json'));print(len(d));print(sorted(d))"
python3 - <<'PY'
import json, requests, zipfile, io
d = json.load(open('/tmp/mi.json'))
for name in ["Expenditure_2027.zip", "Receipts_2026.zip", "Contribution_2008.zip", "Contribution_1998.zip"]:
    if name not in d: print("missing", name); continue
    r = requests.get(d[name], timeout=600); print(name, r.status_code, r.headers.get("content-type"), len(r.content))
    try:
        z = zipfile.ZipFile(io.BytesIO(r.content))
        for i in z.infolist():
            print("  ", i.filename, i.file_size)
            with z.open(i) as f:
                for k in range(3): print("    ", f.readline()[:600])
    except Exception as e: print("  not a zip", r.content[:300])
PY
