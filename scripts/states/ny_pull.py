"""New York: the State Board of Elections publishes every campaign finance disclosure since July 1999 on the state's
open data portal (data.ny.gov): filings, contributions and expenditures, updated daily. This saves each dataset's full
CSV export and splits it into states/ny/<kind>_<year>.parquet by election year (release assets must stay under 2 GB).
No key is needed; an app token (SOCRATA_APP_TOKEN), if set, raises the portal's rate limits."""
import os, subprocess, sys, duckdb
SETS = {"filings": "e9ss-239a", "contrib": "4j2b-6a2j", "exp": "ajsb-8pni"}
OUT = "states/ny"; os.makedirs(OUT, exist_ok=True)
tok = os.environ.get("SOCRATA_APP_TOKEN", "")
con = duckdb.connect()
PAGE = 50000
for kind, vid in SETS.items():
    path = f"/tmp/ny_{kind}.csv"; off = 0
    with open(path, "wb") as out:
        while True:
            url = f"https://data.ny.gov/resource/{vid}.csv?$limit={PAGE}&$offset={off}&$order=:id"
            cmd = ["curl", "-sSfL", "--retry", "6", "--retry-delay", "30", "--retry-all-errors", "-m", "900",
                   "-A", "va-follow-the-money/1.0 (personal open-data project)", url]
            if tok: cmd[1:1] = ["-H", f"X-App-Token: {tok}"]
            body = subprocess.run(cmd, check=True, capture_output=True).stdout
            lines = body.split(b"\n", 1)
            if off and len(lines) > 1: body = lines[1]          # keep the header once
            n = body.count(b"\n") - (1 if not off else 0)
            out.write(body if body.endswith(b"\n") or not body else body + b"\n")
            off += PAGE
            if off % 1_000_000 == 0: print(f"  {kind}: {off:,} rows fetched", flush=True)
            if n < PAGE - 1 or len(lines) < 2 or not lines[1].strip(): break
    print(kind, os.path.getsize(path) // 1_000_000, "MB", flush=True)
    con.execute(f"""create or replace table t as select * from read_csv('{path}', all_varchar=true, header=true,
        strict_mode=false, null_padding=true, parallel=false)""")
    cols = [r[0] for r in con.execute("describe t").fetchall()]
    print("  columns:", cols, flush=True)
    yc = next(c for c in cols if c.lower().replace(" ", "_") == "election_year")
    for (yr,) in con.execute(f'select distinct "{yc}" from t order by 1').fetchall():
        y = yr if yr and yr.isdigit() else "unknown"
        cond = f'"{yc}" = \'{yr}\'' if yr is not None else f'"{yc}" is null'
        con.execute(f"copy (select * from t where {cond}) to '{OUT}/{kind}_{y}.parquet' (format parquet, compression zstd)")
    print("  rows by year:", con.execute(f'select "{yc}", count(*) from t group by 1 order by 1').fetchall(), flush=True)
    os.remove(path)
