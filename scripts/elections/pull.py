"""Virginia election results (statewide grand totals per contest and candidate) from the
Department of Elections' historical results site, one CSV per year. Output: elections/results.parquet"""
import datetime, json, os, subprocess, time, urllib.parse, duckdb

UA = "va-follow-the-money/1.0 (personal open-data project)"
URL = "https://va2.elstats.civera.com/api/download_search.csv?search={}&division_type=grand_total"
os.makedirs("elections", exist_ok=True)
files = []
for y in range(1990, datetime.date.today().year + 1):
    q = urllib.parse.quote(json.dumps({"global": {"years": {"from": y, "to": y}}, "contests": {"candidates": [], "offices": [], "divisions": []},
                                       "voterStats": False, "stages": [], "specialElectionsOnly": False}, separators=(",", ":")))
    out = f"elections/{y}.csv"
    r = subprocess.run(["curl", "-sSL", "--retry", "3", "--max-time", "240", "-A", UA, "-o", out, "-w", "%{http_code}", URL.format(q)], capture_output=True, text=True)
    ok = r.stdout == "200" and os.path.getsize(out) > 0 and open(out).readline().startswith("contest_id")
    print(y, r.stdout, os.path.getsize(out) if os.path.exists(out) else 0, "ok" if ok else "skipped", flush=True)
    if ok: files.append(out)
    elif os.path.exists(out): os.remove(out)
    time.sleep(1.5)
con = duckdb.connect()
con.execute("copy (select * from read_csv(?, all_varchar=true, header=true, union_by_name=true)) to 'elections/results.parquet' (format parquet, compression zstd)", [files])
print(con.execute("select count(*), count(distinct contest_id), min(election_date), max(election_date) from 'elections/results.parquet'").fetchall())
for f in files: os.remove(f)
