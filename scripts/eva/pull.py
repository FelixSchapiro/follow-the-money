"""Virginia state purchasing (eVA) orders from the Virginia Open Data Portal, one CSV per
fiscal year (about 1 GB each). Each year is summed to one row per vendor, buying agency,
type of purchase and month, which is what the site needs to match vendors with donors.
Output: eva/orders_<FY>.parquet. Older years are fetched once; the newest two each run."""
import json, os, subprocess, sys, duckdb

UA = "va-follow-the-money/1.0 (personal open-data project)"
API = "https://data.virginia.gov/api/3/action/package_search?q=eva%20procurement&rows=100"
os.makedirs("eva", exist_ok=True)
have = set(sys.argv[1:])        # file names already saved in the release

def sh(*a):
    return subprocess.run(a, check=True, capture_output=True, text=True).stdout

pk = json.loads(sh("curl", "-sSL", "-A", UA, API))["result"]["results"]
years = {}
for p in pk:
    if not p["name"].startswith("eva-procurement-data-"):
        continue
    fy = p["name"].split("-")[3]
    for r in p.get("resources", []):
        u = r.get("url") or ""
        if (r.get("format") or "").upper() == "CSV" and "dictionary" not in u:
            years[fy] = u
newest = sorted(years)[-2:]
print("fiscal years available", sorted(years), flush=True)
con = duckdb.connect()
con.execute("PRAGMA threads=4"); con.execute("SET preserve_insertion_order=false")
for fy in sorted(years):
    out = f"orders_{fy}.parquet"
    if out in have and fy not in newest and not os.environ.get("REDO"):
        print(fy, "already saved", flush=True); continue
    print(fy, "downloading", years[fy], flush=True)
    subprocess.run(["curl", "-sSL", "--retry", "4", "-A", UA, "-o", "eva/raw.csv", years[fy]], check=True)
    con.execute("create or replace table raw as select * from read_csv('eva/raw.csv', all_varchar=true, header=true, ignore_errors=true, strict_mode=false, null_padding=true, parallel=false)")
    cols = [c[0] for c in con.execute("describe raw").fetchall()]
    # Columns are read by position: some years' headers are malformed, but the order matches SBE's data dictionary.
    C = lambda i: '"' + cols[i].replace('"', '""') + '"' if i < len(cols) else "null"
    order, total, change, ordered, ptype = C(5), C(10), C(11), C(21), C(30)
    ent_code, entity, vendor, vcity, vstate, vzip = C(0), C(1), C(37), C(40), C(41), C(42)
    num = lambda x: f"try_cast(replace(replace({x}, ',', ''), '$', '') as double)"
    date = f"coalesce(try_strptime({ordered}, '%Y/%m/%d'), try_strptime(left({ordered}, 19), '%Y-%m-%d %H:%M:%S'), try_strptime(left({ordered}, 10), '%Y-%m-%d'), try_strptime({ordered}, '%m/%d/%Y %I:%M:%S %p'), try_strptime(split_part({ordered}, ' ', 1), '%m/%d/%Y'))"
    # Each order version is its own row; Line Total Change is the net change from the version before,
    # so summing it gives each line's final value without counting versions twice.
    con.execute(f"""copy (
      select {fy}::int fiscal_year, trim({vendor}) vendor, trim({vcity}) vendor_city, trim({vstate}) vendor_state,
        left(regexp_replace(coalesce({vzip}, ''), '[^0-9]', '', 'g'), 5) vendor_zip5,
        trim({ent_code}) entity_code, trim({entity}) entity, trim({ptype}) purchase_type, strftime({date}, '%Y-%m') "month",
        round(sum(coalesce({num(change)}, 0)), 2) amount,
        count(distinct regexp_replace({order}, '-V[0-9]+$', '')) orders, count(*) lines
      from raw where nullif(trim({vendor}), '') is not null
        and regexp_matches({order}, '^[A-Za-z0-9][A-Za-z0-9_./-]{{3,40}}$') and not regexp_matches({order}, '\s')     -- rows whose columns shifted (bad quoting) fail these
        and regexp_matches(coalesce({ent_code}, ''), '^[A-Z][0-9A-Z]{{2,4}}$')
        and {num(change)} is not null
      group by all) to 'eva/{out}' (format parquet, compression zstd)""")
    n = con.execute(f"select count(*), round(sum(amount)), count(*) filter (where month is null) from 'eva/{out}'").fetchone()
    bad = con.execute(f"select count(*) from raw where not regexp_matches(coalesce({ent_code}, ''), '^[A-Z][0-9A-Z]{{2,4}}$')").fetchone()[0]
    print(fy, "skipped shifted rows", bad, flush=True)
    print(fy, "rows", con.execute("select count(*) from raw").fetchone()[0], "-> summary rows", n[0], "total", n[1], "no date", n[2],
          "| vendor col", cols[37] if len(cols) > 37 else None, flush=True)
    con.execute("drop table raw"); os.remove("eva/raw.csv")
