"""Generic pull for states that publish whole-database CSV downloads.
usage: csv_pull.py <state>   (sources listed in SOURCES below)
Each CSV is converted to Parquet (all text columns) in states/<state>/<name>.parquet and its columns are printed."""
import glob, os, shutil, subprocess, sys, zipfile, duckdb

UA = "va-follow-the-money/1.0 (personal open-data project)"
SOURCES = {
  # Washington Public Disclosure Commission open data (full tables, updated daily)
  "wa": [("contributions", "https://data.wa.gov/api/views/kv7h-kjye/rows.csv?accessType=DOWNLOAD"),
         ("expenditures", "https://data.wa.gov/api/views/tijg-9zyp/rows.csv?accessType=DOWNLOAD"),
         ("summary", "https://data.wa.gov/api/views/3h9x-7bvm/rows.csv?accessType=DOWNLOAD")],
  # Texas Ethics Commission full campaign finance database (one ZIP of many CSVs, updated nightly)
  "tx": [("zip", "https://prd.tecprd.ethicsefile.com/public/cf/public/TEC_CF_CSV.zip")],
}
st = sys.argv[1]
d = f"states/{st}"; os.makedirs(d, exist_ok=True)
con = duckdb.connect()

def to_parquet(src, name):
    subprocess.run(f"iconv -f utf-8 -t utf-8 -c '{src}' > '{src}.u' && mv '{src}.u' '{src}'", shell=True, check=True)
    con.execute(f"""copy (select * from read_csv('{src}', header=true, all_varchar=true, strict_mode=false, null_padding=true,
        ignore_errors=true, parallel=false, sample_size=-1)) to '{d}/{name}.parquet' (format parquet, compression zstd)""")
    n = con.execute(f"select count(*) from '{d}/{name}.parquet'").fetchone()[0]
    cols = [c[0] for c in con.execute(f"describe select * from '{d}/{name}.parquet'").fetchall()]
    print(name, os.path.getsize(src) // 1_000_000, "MB ->", n, "rows,", os.path.getsize(f"{d}/{name}.parquet") // 1_000_000, "MB", cols, flush=True)
    os.remove(src)

ok = True
for name, url in SOURCES[st]:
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
