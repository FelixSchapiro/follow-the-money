"""Look at Wisconsin's Sunshine download dialog and date filters."""
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(); page = b.new_page(accept_downloads=True)
    seen = []
    page.on("request", lambda r: seen.append((r.method, r.url[:400])) if "/api/" in r.url else None)
    page.goto("https://campaignfinance.wi.gov/browse-data/transactions", wait_until="domcontentloaded", timeout=120000)
    page.wait_for_timeout(12000)
    page.get_by_role("button", name="Show Filters Sidebar").first.click(); page.wait_for_timeout(3000)
    side = page.get_by_role("complementary")
    print("FILTERS:", side.inner_text()[:2500].replace("\n", " | "))
    print("INPUTS:", [ (i.get_attribute("name"), i.get_attribute("placeholder"), i.get_attribute("aria-label"), i.get_attribute("type")) for i in side.locator("input").all()][:40])
    seen.clear()
    page.get_by_role("button", name="Download results").first.click(); page.wait_for_timeout(4000)
    dlg = page.get_by_role("dialog")
    print("DIALOGS:", dlg.count())
    if dlg.count(): print("DIALOG:", dlg.first.inner_text()[:1500].replace("\n", " | "))
    print("BUTTONS:", [x.inner_text()[:40] for x in (dlg.first if dlg.count() else page).get_by_role("button").all()][:30])
    for s in seen: print("REQ", s)
    b.close()
