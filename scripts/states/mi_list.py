"""List Michigan's CFR export files (the table on the MiTN download page is built by script)."""
import json, re, sys
from playwright.sync_api import sync_playwright
URL = "https://mi-boe.entellitrak.com/etk-mi-boe-prod/page.request.do?page=gov.mi.boe.component.cfrexport.page.cfrexportdownload"
def list_files():
    out = {}
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page()
        pg.goto(URL, wait_until="networkidle", timeout=120000)
        for _ in range(30):
            for a in pg.locator("a[href*='cfrexportfile']").all():
                out[a.inner_text().strip()] = "https://mi-boe.entellitrak.com/etk-mi-boe-prod/" + a.get_attribute("href")
            nxt = pg.get_by_role("link", name="Next »")
            before = len(out)
            if not nxt.count(): break
            nxt.click(); pg.wait_for_timeout(1500)
            if len(out) == before and _ > 12: break
        b.close()
    return out
if __name__ == "__main__":
    print(json.dumps(list_files(), indent=0))
