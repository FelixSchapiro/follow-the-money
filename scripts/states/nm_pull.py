"""New Mexico Secretary of State CFIS data download: one CSV per filing year and transaction type
(Contributions and Loans, Expenditures). The list of files comes from the same call the site's Data Download page makes."""
import json, os, subprocess, duckdb, urllib.parse
UA = "va-follow-the-money/1.0 (personal open-data project)"
API = "https://login.cfis.sos.state.nm.us/api/"
d = "states/nm"; os.makedirs(d, exist_ok=True)
def get(url, out=None):
    args = ["curl", "-sSL", "--retry", "4", "--max-time", "3600", "-A", UA, "-w", "%{http_code}"]
    r = subprocess.run(args + (["-o", out] if out else []) + [url], capture_output=True, text=True)
    return r.stdout if out is None else r.stdout[-3:], r
body, r = get(API + "DataDownload/GetCheckDatadownload?pageNumber=1&pageSize=500&sortDir=asc&sortedBy=ElectionYear")
code, txt = body[-3:], body[:-3]
print("list", code, txt[:600], flush=True)
items = json.loads(txt)
print(len(items), "files; keys:", list(items[0].keys()) if items else None, flush=True)
con = duckdb.connect(); ok = True
for it in items:
    low = {k.lower(): v for k, v in it.items()}
    year = low.get("electionyear") or low.get("year"); tt = low.get("transactiontype") or low.get("transactiontypeid")
    if not year or not tt: continue
    name = low.get("nameoffile") or low.get("reportname") or low.get("filename") or f"{year}_{tt}"
    url = API + "DataDownload/GetCSVDownloadReport?" + urllib.parse.urlencode({"year": year, "transactionType": tt, "reportFormat": "csv", "fileName": name})
    tag = f"{year}_{str(tt).lower().replace(' ', '')}"
    src = f"{d}/{tag}.csv"
    st, _ = get(url, src)
    if st != "200": print(tag, "download failed", st, flush=True); ok = False; continue
    subprocess.run(f"iconv -f utf-8 -t utf-8 -c '{src}' > '{src}.u'; mv '{src}.u' '{src}'", shell=True)
    con.execute(f"""copy (select * from read_csv('{src}', header=true, all_varchar=true, strict_mode=false, null_padding=true, ignore_errors=true,
        parallel=false, sample_size=-1)) to '{d}/{tag}.parquet' (format parquet, compression zstd)""")
    n = con.execute(f"select count(*) from '{d}/{tag}.parquet'").fetchone()[0]
    cols = [c[0] for c in con.execute(f"describe select * from '{d}/{tag}.parquet'").fetchall()]
    print(tag, name, os.path.getsize(src) // 1_000_000, "MB ->", n, "rows", cols, flush=True)
    os.remove(src)
raise SystemExit(0 if ok else 1)
