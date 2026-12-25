"""Download North Carolina's campaign finance transactions through the State Board's own
transaction search: one date window at a time, using the page's "Export to .CSV" button.
Usage: nc_export.py START END OUTDIR [days_per_window]"""
import csv, datetime as dt, io, os, sys, time
from playwright.sync_api import sync_playwright

URL = "https://cf.ncsbe.gov/CFTxnLkup/AdvancedSearch"

def export(page, d1, d2, path):
    page.goto(URL, wait_until="networkidle", timeout=120000)
    page.fill("input[name='Filter.StartDate']", d1.strftime("%m/%d/%Y"))
    page.fill("input[name='Filter.EndDate']", d2.strftime("%m/%d/%Y"))
    page.get_by_role("button", name="Search", exact=True).click()
    page.wait_for_url("**/Results**", timeout=120000)
    try:
        page.get_by_text("Loading Results").wait_for(state="hidden", timeout=int(os.environ.get("NC_WAIT_S", "240")) * 1000)
    except Exception:
        text = page.inner_text("body")[:400]
        print("  results did not load; page says:", text.replace("\n", " | "), flush=True)
        if any(w in text for w in ("Pardon Our Interruption", "Access Denied", "Forbidden", "verify you are human")):
            raise SystemExit("The State Board's site is refusing automated requests; stopping and not retrying.")
        raise
    btn = page.get_by_role("button", name="Export to .CSV")
    if not btn.count():
        open(path, "w").close(); return 0
    with page.expect_download(timeout=900000) as dl:
        btn.click()
    dl.value.save_as(path)
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        return max(0, sum(1 for _ in csv.reader(f)) - 1)

def main():
    start = dt.date.fromisoformat(sys.argv[1]); end = dt.date.fromisoformat(sys.argv[2]); out = sys.argv[3]
    step = int(sys.argv[4]) if len(sys.argv) > 4 else 7
    budget = float(os.environ.get("NC_BUDGET_MINUTES", "300")) * 60; t0 = time.time()
    os.makedirs(out, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(); page = b.new_page(accept_downloads=True)
        d = start
        while d <= end and time.time() - t0 < budget:
            d2 = min(end, d + dt.timedelta(days=step - 1))
            path = os.path.join(out, f"nc_{d.isoformat()}_{d2.isoformat()}.csv")
            if not os.path.exists(path):
                t = time.time()
                try:
                    n = export(page, d, d2, path)
                except Exception as e:
                    print(f"{d} to {d2}: failed ({type(e).__name__}); stopping this run", flush=True)
                    break
                print(f"{d} to {d2}: {n} rows in {time.time()-t:.0f}s", flush=True)
                time.sleep(5)   # be gentle with the State Board's server
            d = d2 + dt.timedelta(days=1)
        b.close()

if __name__ == "__main__":
    main()
