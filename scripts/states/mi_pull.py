"""Michigan Department of State, MiTN CFR export: zipped, tab-delimited yearly files of contributions,
expenditures and other receipts (1997 on). Saved as states/mi/<type>_<year>.parquet."""
import glob, io, os, subprocess, sys, zipfile, duckdb, requests
sys.path.insert(0, os.path.dirname(__file__))
from mi_list import list_files
d = "states/mi"; os.makedirs(d, exist_ok=True)
files = list_files(); print(len(files), "files", flush=True)
con = duckdb.connect(); ok = True
s = requests.Session(); s.headers["User-Agent"] = "va-follow-the-money/1.0 (personal open-data project)"
for name, url in sorted(files.items()):
    tag = name.lower().replace(".zip", "")          # contribution_2024
    for attempt in range(3):
        try:
            r = s.get(url, timeout=1800); r.raise_for_status(); break
        except Exception as e:
            print(name, "try", attempt + 1, "failed", e, flush=True)
    else:
        ok = False; continue
    z = zipfile.ZipFile(io.BytesIO(r.content)); parts = []
    for i, m in enumerate(z.infolist()):
        p = f"/tmp/{tag}_{i}.tsv"
        with z.open(m) as src, open(p, "wb") as dst:
            for line in src: dst.write(line.decode("cp1252", "replace").encode("utf-8"))
        parts.append(p)
    lst = ", ".join(f"'{p}'" for p in parts)
    con.execute(f"""copy (select * from read_csv([{lst}], delim='\t', quote='', escape='', header=true, all_varchar=true,
        strict_mode=false, null_padding=true, union_by_name=true, parallel=false)) to '{d}/{tag}.parquet' (format parquet, compression zstd)""")
    n = con.execute(f"select count(*) from '{d}/{tag}.parquet'").fetchone()[0]
    print(tag, len(r.content) // 1_000_000, "MB zip ->", n, "rows", flush=True)
    for p in parts: os.remove(p)
raise SystemExit(0 if ok else 1)
