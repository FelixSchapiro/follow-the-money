"""List Michigan's CFR export files (the table on the MiTN download page is built by script)."""
import json, re, sys
from playwright.sync_api import sync_playwright
URL = "https://mi-boe.entellitrak.com/etk-mi-boe-prod/page.request.do?page=gov.mi.boe.component.cfrexport.page.cfrexportdownload"
def list_files():
    out = {}
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page()
        pg.goto(URL, wait_until="networkidle", timeout=120000)
        import math, re as _re
        def grab():
            for a in pg.locator("a[href*='cfrexportfile']").all():
                out[a.inner_text().strip()] = "https://mi-boe.entellitrak.com/etk-mi-boe-prod/" + a.get_attribute("href")
        grab()
        total = int(_re.search(r"(\d+) matching record", pg.inner_text("body")).group(1))
        for i in range(math.ceil(total / 10) + 2):
            pg.evaluate("""() => { const a = [...document.querySelectorAll('a')].find(x => x.textContent.trim().startsWith('Next')); if (a) a.click(); }""")
            pg.wait_for_timeout(1500); grab()
            if len(out) >= total: break
        print(f"listed {len(out)} of {total}", file=sys.stderr)
        b.close()
    return out
if __name__ == "__main__":
    print(json.dumps(list_files(), indent=0))
