"""Generic pull for states that publish whole-database CSV downloads.
usage: csv_pull.py <state>   (sources listed in SOURCES below)
Each CSV is converted to Parquet (all text columns) in states/<state>/<name>.parquet and its columns are printed."""
import glob, os, shutil, subprocess, sys, zipfile, duckdb

UA = "va-follow-the-money/1.0 (personal open-data project)"
SOURCES = {
  # Washington Public Disclosure Commission open data (full tables, updated daily)
  # (dataset ids are looked up by title in the Socrata catalog, so a renamed id doesn't break the pull)
  "wa": [("contributions", "socrata:Contributions to Candidates and Political Committees"),
         ("expenditures", "socrata:Expenditures by Candidates and Political Committees"),
         ("summary", "socrata:Campaign Finance Summary"),
         ("loans", "socrata:Loans to Candidates and Political Committees")],
  # Texas Ethics Commission full campaign finance database (one ZIP of many CSVs, updated nightly)
  "tx": [("zip", "https://prd.tecprd.ethicsefile.com/public/cf/public/TEC_CF_CSV.zip")],
  # Colorado TRACER bulk files, one ZIP per year and type
  # Minnesota Campaign Finance Board downloads (itemized items over $200, all filer types, refreshed with each filing period).
  # The page gives each file a numeric link that can change, so links are found by the file name they serve.
  "mn": [("contributions", "mnpage:All - Itemized Contributions Received"),
         ("expenditures", "mnpage:All - Itemized General Expenditures and Contributions Made"),
         ("independent", "mnpage:All - Itemized Independent Expenditures")],
  # Indiana Election Division (same TRACER system as Colorado), one ZIP per year and type
  "in": [(f"{y}_{k}", f"https://campaignfinance.in.gov/PublicSite/Docs/BulkDataDownloads/{y}_{k}Data.csv.zip")
         for y in range(2000, 2027) for k in ("Contribution", "Expenditure")],
  # Oklahoma Ethics Commission (Guardian) and Nebraska Accountability and Disclosure Commission: TRACER yearly extracts
  "ok": [(f"{y}_{k}", f"https://guardian.ok.gov/PublicSite/Docs/BulkDataDownloads/{y}_{k}.csv.zip")
         for y in range(2015, 2027) for k in ("ContributionLoanExtract", "ExpenditureExtract")],
  "ne": [(f"{y}_{k}", f"https://nadc-e.nebraska.gov/PublicSite/Docs/BulkDataDownloads/{y}_{k}.csv.zip")
         for y in range(2021, 2027) for k in ("ContributionLoanExtract", "ExpenditureExtract")],
  # Hawaii Campaign Spending Commission files on the state's open data portal (found by file name through the CKAN API)
  "hi": [(n, "ckan:opendata.hawaii.gov:" + n) for n in ("ccscha", "ccschb", "ccschc", "ccschd", "ncscha", "ncschb1", "ncschb2", "ncschc")],
  "co": [(f"{y}_{k}", f"https://tracer.sos.colorado.gov/PublicSite/Docs/BulkDataDownloads/{y}_{k}Data.csv.zip")
         for y in range(2000, 2027) for k in ("Contribution", "Expenditure", "Loan")],
}
st = sys.argv[1]
d = f"states/{st}"; os.makedirs(d, exist_ok=True)
con = duckdb.connect()

def to_parquet(src, name):
    # Drop bytes that aren't valid UTF-8 (iconv exits non-zero when it drops any, which is fine here).
    subprocess.run(f"iconv -f utf-8 -t utf-8 -c '{src}' > '{src}.u'; mv '{src}.u' '{src}'", shell=True)
    con.execute(f"""copy (select * from read_csv('{src}', header=true, all_varchar=true, strict_mode=false, null_padding=true,
        ignore_errors=true, parallel=false, sample_size=-1)) to '{d}/{name}.parquet' (format parquet, compression zstd)""")
    n = con.execute(f"select count(*) from '{d}/{name}.parquet'").fetchone()[0]
    cols = [c[0] for c in con.execute(f"describe select * from '{d}/{name}.parquet'").fetchall()]
    print(name, os.path.getsize(src) // 1_000_000, "MB ->", n, "rows,", os.path.getsize(f"{d}/{name}.parquet") // 1_000_000, "MB", cols, flush=True)
    os.remove(src)

ok = True
def socrata(title):
    import json, urllib.parse
    q = urllib.parse.quote(title)
    r = subprocess.run(["curl", "-sS", "--max-time", "60", "-A", UA, f"https://api.us.socrata.com/api/catalog/v1?domains=data.wa.gov&search_context=data.wa.gov&q={q}&limit=20"], capture_output=True, text=True)
    for x in json.loads(r.stdout).get("results", []):
        if x["resource"]["name"].strip().lower() == title.lower() and x["resource"].get("type") == "dataset":
            print(title, "->", x["resource"]["id"], flush=True)
            return "soda:" + x["resource"]["id"]
    print(title, "not found in catalog", [x["resource"]["name"] for x in json.loads(r.stdout).get("results", [])][:10], flush=True)

def soda_pages(rid, out, page=50000):
    """Download a whole Socrata table through its paged CSV endpoint (the bulk export link answers 410)."""
    import time
    off, n = 0, 0
    with open(out, "wb") as w:
        while True:
            u = f"https://data.wa.gov/resource/{rid}.csv?$limit={page}&$offset={off}&$order=:id"
            r = subprocess.run(["curl", "-sS", "--retry", "5", "--retry-delay", "10", "--max-time", "600", "-A", UA, "-w", "%{http_code}", "-o", out + ".part", u], capture_output=True, text=True)
            if r.stdout != "200": print(rid, "page failed at", off, r.stdout, flush=True); return False
            with open(out + ".part", "rb") as fh:
                head = fh.readline()
                rows = fh.read()
            if off == 0: w.write(head)
            if not rows.strip(): break
            w.write(rows if rows.endswith(b"\n") else rows + b"\n")
            k = rows.count(b"\n"); n += k; off += page
            if off % 1000000 == 0: print(rid, "rows so far", off, flush=True)
            time.sleep(0.5)
    os.remove(out + ".part"); print(rid, "pages done", off, flush=True); return True

MN_PAGE = "https://cfb.mn.gov/reports-and-data/self-help/data-downloads/campaign-finance/"
def mnpage(prefix):
    import re
    page = subprocess.run(["curl", "-sSL", "--max-time", "60", "-A", UA, MN_PAGE], capture_output=True, text=True).stdout
    for q in sorted(set(re.findall(r'\?download=-?\d+', page))):
        h = subprocess.run(["curl", "-sSI", "--max-time", "60", "-A", UA, MN_PAGE + q], capture_output=True, text=True).stdout
        m = re.search(r'filename="([^"]+)"', h)
        if m and m.group(1).startswith(prefix):
            print(prefix, "->", q, m.group(1), flush=True); return MN_PAGE + q
    print(prefix, "not found on page", flush=True)

_ckan = {}
def ckan(host, fname):
    import json
    if host not in _ckan:
        r = subprocess.run(["curl", "-sS", "--max-time", "60", "-A", UA, f"https://{host}/api/3/action/package_search?q=campaign&rows=200"], capture_output=True, text=True)
        _ckan[host] = [res["url"] for p in json.loads(r.stdout)["result"]["results"] for res in p.get("resources", [])]
    for u in _ckan[host]:
        if u.split("/")[-1].lower() == fname + ".csv":
            print(fname, "->", u, flush=True); return u
    print(fname, "not found on", host, flush=True)

for name, url in SOURCES[st]:
    if url.startswith("ckan:"):
        _, host, fname = url.split(":", 2)
        url = ckan(host, fname)
        if not url: ok = False; continue
    if url.startswith("mnpage:"):
        url = mnpage(url[7:])
        if not url: ok = False; continue
    if url.startswith("socrata:"):
        rid = socrata(url[8:])
        if not rid: ok = False; continue
        if not soda_pages(rid[5:], f"{d}/{name}.csv"): ok = False; continue
        to_parquet(f"{d}/{name}.csv", name); continue
    out = f"{d}/{name}.download"
    r = subprocess.run(["curl", "-sSL", "--retry", "4", "--max-time", "3600", "-A", UA, "-o", out, "-w", "%{http_code}", url], capture_output=True, text=True)
    if r.stdout != "200":
        print(name, "download failed", r.stdout, r.stderr[-300:], flush=True); ok = False; continue
    if zipfile.is_zipfile(out):
        x = f"{d}/x"; shutil.rmtree(x, ignore_errors=True)
        zipfile.ZipFile(out).extractall(x); os.remove(out)
        files = sorted(glob.glob(f"{x}/**/*.csv", recursive=True))
        print("zip has", len(files), "csv files:", [os.path.basename(f) for f in files], flush=True)
        # Files split into parts (contribs_01.csv, contribs_02.csv ...) are joined into one table per family.
        fams = {}
        for f in files:
            fam = os.path.splitext(os.path.basename(f))[0].rstrip("0123456789").rstrip("_-").lower() or "file"
            fams.setdefault(fam, []).append(f)
        for fam, fs in fams.items():
            merged = f"{d}/{fam}.csv"
            with open(merged, "wb") as w:
                for i, f in enumerate(fs):
                    with open(f, "rb") as fh:
                        if i: fh.readline()        # skip repeated header
                        shutil.copyfileobj(fh, w)
                    os.remove(f)
            to_parquet(merged, fam)
        shutil.rmtree(x, ignore_errors=True)
    else:
        os.rename(out, f"{d}/{name}.csv"); to_parquet(f"{d}/{name}.csv", name)
sys.exit(0 if ok else 1)
