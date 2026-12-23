"""Virginia-related records from two free IRS files.

1. Political organizations (527s), Forms 8871 and 8872, from the IRS full data file
   (pipe-delimited text, about 3 GB unzipped). Kept:
     - every organization's registration (8871), officers/directors and related entities,
       and every 8872 report header (small);
     - Schedule A contributions and Schedule B expenditures of "Virginia-related"
       organizations: based in Virginia, or reporting any payment to a Virginia recipient;
     - plus any Schedule A gift from a Virginia contributor and any Schedule B payment to a
       Virginia recipient, whatever the organization.
2. Exempt organizations registered in Virginia (IRS Business Master File, eo_va.csv).
Output: irs/*.parquet
"""
import csv, io, os, subprocess, sys, zipfile, duckdb

UA = "va-follow-the-money/1.0 (personal open-data project)"
POD = "https://forms.irs.gov/app/pod/dataDownload/fullData"
BMF = "https://www.irs.gov/pub/irs-soi/eo_va.csv"
os.makedirs("irs", exist_ok=True)

def fetch(url, out):
    subprocess.run(["curl", "-sS", "-L", "--retry", "4", "--max-time", "1800", "-A", UA, "-o", out, url], check=True)

COLS = {
  "1": ["rec", "form", "form_id", "initial", "amended", "final", "ein", "org_name", "addr1", "addr2", "city", "state", "zip", "zip4",
        "email", "established", "custodian", "cust_addr1", "cust_addr2", "cust_city", "cust_state", "cust_zip", "cust_zip4",
        "contact", "contact_addr1", "contact_addr2", "contact_city", "contact_state", "contact_zip", "contact_zip4",
        "bus_addr1", "bus_addr2", "bus_city", "bus_state", "bus_zip", "bus_zip4", "exempt_8872", "exempt_state", "exempt_990",
        "purpose", "material_change", "submitted", "related_flag", "eain_flag"],
  "D": ["rec", "form_id", "row_id", "org_name", "ein", "name", "title", "addr1", "addr2", "city", "state", "zip", "zip4", "x"],
  "R": ["rec", "form_id", "row_id", "org_name", "ein", "entity", "relationship", "addr1", "addr2", "city", "state", "zip", "zip4", "x"],
  "2": ["rec", "form", "form_id", "period_begin", "period_end", "initial", "amended", "final", "change", "org_name", "ein",
        "addr1", "addr2", "city", "state", "zip", "zip4", "email", "established", "custodian", "cust_addr1", "cust_addr2",
        "cust_city", "cust_state", "cust_zip", "cust_zip4", "contact", "contact_addr1", "contact_addr2", "contact_city",
        "contact_state", "contact_zip", "contact_zip4", "bus_addr1", "bus_addr2", "bus_city", "bus_state", "bus_zip", "bus_zip4",
        "report_type", "x41", "x42", "election_date", "election_state", "sched_a_total", "sched_a_ind", "sched_b_total", "sched_b_ind",
        "submitted", "x50"],
  "A": ["rec", "form_id", "row_id", "org_name", "ein", "name", "addr1", "addr2", "city", "state", "zip", "zip4",
        "employer", "amount", "occupation", "aggregate_ytd", "date", "x"],
  "B": ["rec", "form_id", "row_id", "org_name", "ein", "name", "addr1", "addr2", "city", "state", "zip", "zip4",
        "employer", "amount", "occupation", "date", "purpose", "x"],
}

def lines(zf):
    name = zf.namelist()[0]
    with zf.open(name) as fh:
        for raw in io.TextIOWrapper(fh, encoding="latin-1", newline="\n"):
            yield raw.rstrip("\r\n").split("|")

fetch(POD, "pod.zip")
zf = zipfile.ZipFile("pod.zip")
# pass 1: which organizations are Virginia-related
va = set()
for f in lines(zf):
    t = f[0]
    if t == "1" and len(f) > 12 and f[11].strip().upper() == "VA": va.add(f[6])
    elif t == "2" and len(f) > 44 and (f[14].strip().upper() == "VA" or f[43].strip().upper() == "VA"): va.add(f[10])
    elif t == "B" and len(f) > 10 and f[9].strip().upper() == "VA": va.add(f[4])
print("virginia-related organizations", len(va), flush=True)
# pass 2: write the kept rows
writers, files, kept = {}, {}, {}
for t, cols in COLS.items():
    files[t] = open(f"irs/{t}.csv", "w", newline="", encoding="utf-8")
    writers[t] = csv.writer(files[t]); writers[t].writerow(cols); kept[t] = 0
for f in lines(zf):
    t = f[0]
    if t not in COLS:
        continue
    if t == "A" and not (f[4] in va or (len(f) > 9 and f[9].strip().upper() == "VA")):
        continue
    if t == "B" and not (f[4] in va or (len(f) > 9 and f[9].strip().upper() == "VA")):
        continue
    n = len(COLS[t])
    row = (f + [""] * n)[:n] if len(f) <= n else f[:n - 1] + ["|".join(f[n - 1:])]
    writers[t].writerow([x.strip() for x in row]); kept[t] += 1
for fh in files.values(): fh.close()
print("kept rows", kept, flush=True)
os.remove("pod.zip")

fetch(BMF, "irs/eo_va.csv")
con = duckdb.connect()
names = {"1": "pol_orgs", "D": "pol_officers", "R": "pol_related", "2": "pol_reports", "A": "pol_contributions", "B": "pol_expenditures"}
for t, nm in names.items():
    con.execute(f"copy (select * from read_csv('irs/{t}.csv', all_varchar=true, header=true)) to 'irs/{nm}.parquet' (format parquet, compression zstd)")
    os.remove(f"irs/{t}.csv")
con.execute("copy (select * from read_csv('irs/eo_va.csv', all_varchar=true, header=true)) to 'irs/eo_va.parquet' (format parquet, compression zstd)")
os.remove("irs/eo_va.csv")
for fn in sorted(os.listdir("irs")):
    print(fn, os.path.getsize(f"irs/{fn}") // 1024, "KB", con.execute(f"select count(*) from 'irs/{fn}'").fetchone()[0], "rows")
