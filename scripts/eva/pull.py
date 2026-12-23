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
    if out in have and fy not in newest:
        print(fy, "already saved", flush=True); continue
    print(fy, "downloading", years[fy], flush=True)
    subprocess.run(["curl", "-sSL", "--retry", "4", "-A", UA, "-o", "eva/raw.csv", years[fy]], check=True)
    con.execute("create or replace table raw as select * from read_csv('eva/raw.csv', all_varchar=true, header=true, normalize_names=true, ignore_errors=true, strict_mode=false, null_padding=true, parallel=false)")
    cols = {c[0] for c in con.execute("describe raw").fetchall()}
    def col(*names):
        for n in names:
            if n in cols: return n
        return "null"
    vendor, entity, ent_code = col("vendor_name"), col("entity_description"), col("entity_code")
    total, ordered = col("line_total"), col("ordered_date", "po_date", "order_date")
    ptype, status = col("procurement_transaction_desc"), col("order_status")
    con.execute(f"""copy (
      select {fy}::int fiscal_year, trim({vendor}) vendor, trim({ent_code}) entity_code, trim({entity}) entity,
        trim({ptype}) purchase_type, strftime(try_cast({ordered} as timestamp), '%Y-%m') "month",
        round(sum(try_cast(replace({total}, ',', '') as double)), 2) amount, count(distinct {col("order_")}) orders, count(*) lines
      from raw where coalesce(lower({status}), '') <> 'canceled' and {vendor} is not null
      group by all) to 'eva/{out}' (format parquet, compression zstd)""")
    n = con.execute(f"select count(*), round(sum(amount)) from 'eva/{out}'").fetchone()
    print(fy, "rows", con.execute("select count(*) from raw").fetchone()[0], "-> summary rows", n[0], "total", n[1], flush=True)
    con.execute("drop table raw"); os.remove("eva/raw.csv")
