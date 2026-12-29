"""Look at how Wisconsin's Sunshine site loads and downloads transactions (the requests it makes)."""
import json
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(); page = b.new_page(accept_downloads=True)
    seen = []
    def rq(r):
        if "campaignfinance.wi.gov" in r.url and r.resource_type in ("xhr", "fetch"):
            seen.append((r.method, r.url[:300], (r.post_data or "")[:600]))
    page.on("request", rq)
    page.goto("https://campaignfinance.wi.gov/browse-data/transactions", wait_until="domcontentloaded", timeout=120000)
    page.wait_for_timeout(15000)
    for s in seen: print("REQ", s)
    seen.clear()
    btn = page.get_by_role("button", name="Download results")
    print("download buttons:", btn.count())
    try:
        btn.first.click(); page.wait_for_timeout(5000)
        print("after click text:", page.inner_text("body")[:1500].replace("\n", " | "))
        for s in seen: print("REQ2", s)
    except Exception as e: print("click failed", e)
    b.close()
