"""Pennsylvania Department of State campaign finance full exports, one ZIP per year (2000 on).
Each year's five files are saved as Parquet in states/pa/<kind>_<year>.parquet. Years already
saved are skipped unless the source file changed (tracked by Last-Modified in states/pa/seen.txt)."""
import csv, datetime, glob, os, re, shutil, subprocess, sys, zipfile, duckdb

UA = "va-follow-the-money/1.0 (personal open-data project)"
URL = "https://www.pa.gov/content/dam/copapwp-pagov/en/dos/resources/voting-and-elections/campaign-finance/campaign-finance-data/{}.zip"
COLS = {
 "filer": "CampaignfinanceID,FILERID,EYEAR,SubmittedDate,CYCLE,AMMEND,TERMINATE,FILERTYPE,FILERNAME,OFFICE,DISTRICT,PARTY,ADDRESS1,ADDRESS2,CITY,STATE,ZIPCODE,COUNTY,PHONE,BEGINNING,MONETARY,INKIND",
 "contrib": "CampaignFinanceID,FilerID,EYEAR,SubmittedDate,CYCLE,Section,CONTRIBUTOR,ADDRESS1,ADDRESS2,CITY,STATE,ZIPCODE,OCCUPATION,ENAME,EADDRESS1,EADDRESS2,ECITY,ESTATE,EZIPCODE,CONTDATE1,CONTAMT1,CONTDATE2,CONTAMT2,CONTDATE3,CONTAMT3,CONTDESC",
 "expense": "CampaignFinanceID,FILERID,EYEAR,SubmittedDate,CYCLE,EXPNAME,ADDRESS1,ADDRESS2,CITY,STATE,ZIPCODE,EXPDATE,EXPAMT,EXPDESC",
 "debt": "CampaignFinanceID,FILERID,EYEAR,SubmittedDate,CYCLE,DBTNAME,ADDRESS1,ADDRESS2,CITY,STATE,ZIPCODE,DBTDATE,DBTAMT,DBTDESC",
 "receipt": "CampaignFinanceID,FILERID,EYEAR,SubmittedDate,CYCLE,RECNAME,ADDRESS1,ADDRESS2,CITY,STATE,ZIPCODE,RECDESC,RECDATE,RECAMT",
}
os.makedirs("states/pa", exist_ok=True)

FIELD = re.compile(r'"(.*?)"(?=,|$)|([^,]*)(?=,|$)')
def rewrite(path, ncols):
    """The exports quote text fields but don't escape quotes inside them (Martin"s, 2.5" BUTTONS), which throws a
    CSV reader off for the rest of the file. Read each line ourselves (a quoted field ends at a quote followed by a
    comma or the line end) and write a standard CSV. Returns how many lines didn't have the expected field count."""
    import csv
    bad = 0
    with open(path, encoding="utf-8", errors="replace", newline="") as src, open(path + ".csv", "w", newline="", encoding="utf-8") as dst:
        w = csv.writer(dst)
        for line in src:
            line = line.rstrip("\r\n")
            if not line: continue
            out, pos = [], 0
            while pos <= len(line):
                m = FIELD.match(line, pos)
                out.append(m.group(1) if m.group(1) is not None else m.group(2))
                pos = m.end() + 1
            if len(out) != ncols: bad += 1
            w.writerow(out)
    os.replace(path + ".csv", path)
    return bad
seen = dict(l.rstrip("\n").split("\t", 1) for l in open("states/pa/seen.txt")) if os.path.exists("states/pa/seen.txt") else {}
con = duckdb.connect()
changed = []
for y in range(2000, datetime.date.today().year + 1):
    head = subprocess.run(["curl", "-sIL", "-A", UA, "--max-time", "60", URL.format(y)], capture_output=True, text=True).stdout
    lm = next((l.split(":", 1)[1].strip() for l in head.splitlines() if l.lower().startswith("last-modified")), "")
    if " 200" not in head:
        print(y, "not available", flush=True); continue
    if os.environ.get("FORCE") != "1" and seen.get(str(y)) == lm and len(glob.glob(f"states/pa/*_{y}.parquet")) >= 3:
        print(y, "unchanged", lm, flush=True); continue
    z = f"states/pa/{y}.zip"
    r = subprocess.run(["curl", "-sSL", "--retry", "4", "--max-time", "1200", "-A", UA, "-o", z, "-w", "%{http_code}", URL.format(y)], capture_output=True, text=True)
    if r.stdout != "200" or not zipfile.is_zipfile(z):
        print(y, "download failed", r.stdout, flush=True); continue
    d = f"states/pa/x{y}"; shutil.rmtree(d, ignore_errors=True)
    zipfile.ZipFile(z).extractall(d)
    print(y, "files", [os.path.relpath(x, d) for x in glob.glob(f"{d}/**/*", recursive=True)], flush=True)
    for f in glob.glob(f"{d}/**/*.txt", recursive=True):
        subprocess.run(f"iconv -f latin1 -t utf-8 '{f}' > '{f}.u' && mv '{f}.u' '{f}'", shell=True, check=True)
        kind = os.path.basename(f).split("_")[0].lower()
        if kind not in COLS: print(y, "unknown file", f, flush=True); continue
        first = open(f, encoding="utf-8").readline()
        full = COLS[kind].split(",")
        # The 2002 export has no header and leaves out the report id and submitted date (the first and fourth columns).
        short = [c for c in full if c.lower() not in ("campaignfinanceid", "submitteddate")]
        n0 = len(next(csv.reader([first])))
        layout = short if (not first.upper().startswith("CAMPAIGNFINANCEID") and n0 == len(short)) else full
        bad = rewrite(f, len(layout))
        print(y, kind, "lines with an unexpected field count:", bad, flush=True)
        has_header = first.upper().startswith("CAMPAIGNFINANCEID")
        # Use the file's own header when it has one: older years leave out columns (Section, for example)
        # that the current layout has, and imposing the current layout would shift every value after the gap.
        names = [c.strip().strip('"') for c in first.strip().split(",")] if has_header else layout
        if has_header and len(names) != len(COLS[kind].split(",")):
            print(y, kind, "header differs from the current layout:", names, flush=True)
        try:
            con.execute(f"""copy (select *, {y} AS file_year from read_csv('{f}', delim=',', quote='"', escape='"', header={str(has_header).lower()},
                  auto_detect=false, columns={{{', '.join(f"'{c}': 'VARCHAR'" for c in names)}}}, strict_mode=false, null_padding=true,
                  ignore_errors=true, parallel=false))
                to 'states/pa/{kind}_{y}.parquet' (format parquet, compression zstd)""")
        except Exception as e:
            print(y, kind, "FAILED", str(e)[:300], flush=True); continue
        n = con.execute(f"select count(*) from 'states/pa/{kind}_{y}.parquet'").fetchone()[0]
        print(y, kind, "header" if has_header else "no header", n, "rows", flush=True)
    shutil.rmtree(d, ignore_errors=True); os.remove(z)
    seen[str(y)] = lm; changed.append(y)
with open("states/pa/seen.txt", "w") as fh:
    for k, v in sorted(seen.items()): fh.write(f"{k}\t{v}\n")
print("changed years", changed)
