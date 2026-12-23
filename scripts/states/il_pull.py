"""Illinois State Board of Elections campaign disclosure files (tab-separated, refreshed daily).
Each file is saved as Parquet, all columns as text, in states/il/."""
import os, subprocess, sys, time, duckdb

UA = "va-follow-the-money/1.0 (personal open-data project)"
BASE = "https://elections.il.gov/campaigndisclosuredatafiles/"
FILES = ["Committees", "Candidates", "CanElections", "CmteCandidateLinks", "CmteOfficerLinks", "Officers", "PrevOfficers",
         "FiledDocs", "D2Totals", "Receipts", "Expenditures", "Investments"]
os.makedirs("states/il", exist_ok=True)
con = duckdb.connect()
bad = []
for name in FILES:
    raw = f"states/il/{name}.txt"
    r = subprocess.run(["curl", "-sSL", "--retry", "4", "--max-time", "1800", "-A", UA, "-o", raw, "-w", "%{http_code}", BASE + name + ".txt"],
                       capture_output=True, text=True)
    if r.stdout != "200" or not os.path.exists(raw) or os.path.getsize(raw) < 100:
        print(name, "download failed", r.stdout, r.stderr[-300:], flush=True); bad.append(name); continue
    subprocess.run(f"iconv -f latin1 -t utf-8 '{raw}' > '{raw}.u' && mv '{raw}.u' '{raw}'", shell=True, check=True)
    # Files are tab-separated with a header row; some fields contain stray quotes, so turn quoting off.
    con.execute(f"""copy (select * from read_csv('{raw}', delim='\t', quote='', escape='', header=true, all_varchar=true,
        strict_mode=false, null_padding=true, ignore_errors=true, parallel=false))
        to 'states/il/{name}.parquet' (format parquet, compression zstd)""")
    n = con.execute(f"select count(*) from 'states/il/{name}.parquet'").fetchone()[0]
    cols = [c[0] for c in con.execute(f"describe select * from 'states/il/{name}.parquet'").fetchall()]
    print(name, os.path.getsize(raw) // 1_000_000, "MB ->", n, "rows,", os.path.getsize(f"states/il/{name}.parquet") // 1_000_000, "MB", cols, flush=True)
    os.remove(raw)
    time.sleep(2)
sys.exit(1 if "Receipts" in bad or "Committees" in bad else 0)
