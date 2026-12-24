"""Missouri Ethics Commission: save the campaign finance "Export to CSV" files (reports filed 2011 on), one file per
report type and year, as states/mo/<type>_<year>.parquet. The page is the Commission's own export form; this picks
each type and year in turn, slowly. Missouri law bars commercial use of these records; this project is non-commercial."""
import os, sys, time, duckdb
from playwright.sync_api import sync_playwright
URL = "https://mec.mo.gov/MEC/Campaign_Finance/CF_ContrCSV.aspx"
OUT = "states/mo"; os.makedirs(OUT, exist_ok=True)
TYPES = {"CD1_A": "contrib", "CD1_B": "nonitem", "CD1A": "fundraiser", "CD1_C": "loan_small", "CD1B1_A": "loan",
         "CD3_A": "exp_small", "CD3_B": "exp", "CD3_C": "contrib_made", "CD1B2_A": "loan_pay", "summary": "summary",
         "CommitteeData": "committee"}
only = sys.argv[1:]   # optional: limit to some years
con = duckdb.connect(); failed = 0
with sync_playwright() as p:
    b = p.chromium.launch(); page = b.new_page(accept_downloads=True)
    page.goto(URL, wait_until="domcontentloaded", timeout=120000); page.wait_for_selector("select", timeout=60000)
    years = [o for o in page.locator("select").nth(1).locator("option").all_inner_texts() if o.strip().isdigit()]
    for yr in years:
        if only and yr not in only: continue
        for val, name in TYPES.items():
            path = f"/tmp/mo_{name}_{yr}.csv"
            for attempt in range(3):
                try:
                    page.goto(URL, wait_until="domcontentloaded", timeout=120000); page.wait_for_selector("select", timeout=60000)
                    page.locator("select").nth(0).select_option(val)
                    page.wait_for_load_state("load"); page.wait_for_timeout(1500)
                    page.locator("select").nth(1).select_option(yr)
                    page.wait_for_load_state("load"); page.wait_for_timeout(1500)
                    with page.expect_download(timeout=900000) as dl:
                        page.get_by_role("button", name="Export to CSV").click()
                    dl.value.save_as(path); break
                except Exception as e:
                    print(f"{name} {yr}: try {attempt+1} failed ({type(e).__name__}: {str(e)[:120]})", flush=True); time.sleep(30)
            else:
                failed += 1; continue
            u8 = path + ".u8"
            with open(path, "rb") as f, open(u8, "wb") as g:
                for line in f: g.write(line.decode("cp1252", "replace").encode("utf-8"))
            try:
                con.execute(f"""copy (select * from read_csv('{u8}', all_varchar=true, header=true, strict_mode=false, null_padding=true))
                    to '{OUT}/{name}_{yr}.parquet' (format parquet, compression zstd)""")
                n = con.execute(f"select count(*) from '{OUT}/{name}_{yr}.parquet'").fetchone()[0]
            except Exception as e:
                n = f"unreadable ({str(e)[:150]})"; failed += 1
            if yr == years[0] or yr == "2024":
                print(f"   head {name}: {open(u8, encoding='utf-8').readline()[:600].strip()}", flush=True)
            print(f"{name} {yr}: {os.path.getsize(path)//1000} KB, {n} rows", flush=True)
            os.remove(path); os.remove(u8); time.sleep(5)
    b.close()
raise SystemExit(1 if failed else 0)
