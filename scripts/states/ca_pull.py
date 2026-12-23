"""California Cal-Access raw data export (one ~1.6 GB ZIP of tab-separated tables, refreshed daily).
Only the campaign tables the site needs are extracted, one at a time, to keep disk use down."""
import os, re, shutil, subprocess, zipfile, duckdb

UA = "va-follow-the-money/1.0 (personal open-data project)"
URL = "https://campaignfinance.cdn.sos.ca.gov/dbwebexport.zip"
WANT = ["FILERNAME_CD", "FILERS_CD", "FILER_FILINGS_CD", "FILER_TO_FILER_TYPE_CD", "FILER_TYPES_CD", "CVR_CAMPAIGN_DISCLOSURE_CD",
        "CVR_SO_CD", "CVR2_SO_CD", "RCPT_CD", "EXPN_CD", "LOAN_CD", "SMRY_CD", "S497_CD", "S496_CD", "DEBT_CD", "LOOKUP_CODES_CD"]
d = "states/ca"; os.makedirs(d, exist_ok=True)
z = f"{d}/export.zip"
r = subprocess.run(["curl", "-sSL", "--retry", "4", "--max-time", "5400", "-A", UA, "-o", z, "-w", "%{http_code}", URL], capture_output=True, text=True)
if r.stdout != "200": raise SystemExit(f"download failed {r.stdout} {r.stderr[-300:]}")
print("zip", os.path.getsize(z) // 1_000_000, "MB", flush=True)
zf = zipfile.ZipFile(z)
names = {re.sub(r"\.TSV$", "", os.path.basename(n).upper()): n for n in zf.namelist() if n.upper().endswith(".TSV")}
print("tables in zip:", len(names), sorted(names)[:80], flush=True)
con = duckdb.connect(); con.execute("set preserve_insertion_order=false")
ok = True
for t in WANT:
    if t not in names: print(t, "not in zip", flush=True); ok = False; continue
    src = f"{d}/{t}.tsv"
    with zf.open(names[t]) as fin, open(src, "wb") as fout: shutil.copyfileobj(fin, fout, 16 << 20)
    # Cal-Access files are mostly Windows-1252; raw quote marks appear inside fields, so quoting is off.
    subprocess.run(f"iconv -f cp1252 -t utf-8 -c '{src}' > '{src}.u'; mv '{src}.u' '{src}'", shell=True)
    con.execute(f"""copy (select * from read_csv('{src}', delim='\\t', quote='', escape='', header=true, all_varchar=true,
        strict_mode=false, null_padding=true, ignore_errors=true, parallel=false, sample_size=-1))
        to '{d}/{t.lower()}.parquet' (format parquet, compression zstd)""")
    n = con.execute(f"select count(*) from '{d}/{t.lower()}.parquet'").fetchone()[0]
    lines = int(subprocess.run(f"wc -l < '{src}'", shell=True, capture_output=True, text=True).stdout)
    cols = [c[0] for c in con.execute(f"describe select * from '{d}/{t.lower()}.parquet'").fetchall()]
    print(t, os.path.getsize(src) // 1_000_000, "MB,", lines - 1, "lines ->", n, "rows,", os.path.getsize(f"{d}/{t.lower()}.parquet") // 1_000_000, "MB", cols, flush=True)
    os.remove(src)
os.remove(z)
if not ok: raise SystemExit(1)
