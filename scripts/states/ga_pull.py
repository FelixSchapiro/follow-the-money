"""Georgia: save the State Ethics Commission's PeachFile bulk downloads (contributions, expenditures,
investments, one file per filing year) from its public Download Data page. PeachFile holds filings
made in the new system; this saves every year the page lists."""
import os, re, sys, zipfile
from playwright.sync_api import sync_playwright

URL = "https://peachfile.ethics.ga.gov/public/cf/downloads"
OUT = "states/ga/raw"; os.makedirs(OUT, exist_ok=True)
KINDS = {"Contributions": "contributions", "Expenditures": "expenditures", "Investments": "investments"}

with sync_playwright() as p:
    b = p.chromium.launch(); page = b.new_page(accept_downloads=True)
    page.goto(URL, wait_until="networkidle", timeout=120000)
    page.wait_for_selector("table tr td a", timeout=60000)
    print("data as of:", re.sub(r"\s+", " ", page.inner_text("body"))[:0] or "", flush=True)
    rows = page.locator("table tbody tr")
    for i in range(rows.count()):
        row = rows.nth(i); label = row.locator("td").first.inner_text().strip()
        kind = next((v for k, v in KINDS.items() if label.startswith(k)), None)
        if not kind: print("skip row", label); continue
        links = row.locator("td").last.locator("a")
        for j in range(links.count()):
            yr = links.nth(j).inner_text().strip()
            with page.expect_download(timeout=600000) as dl:
                links.nth(j).click()
            d = dl.value; ext = os.path.splitext(d.suggested_filename)[1] or ".bin"
            path = f"{OUT}/{kind}_{yr}{ext}"; d.save_as(path)
            print(f"{kind} {yr}: {d.suggested_filename} {os.path.getsize(path)} bytes", flush=True)
            page.wait_for_timeout(3000)
    b.close()

for f in sorted(os.listdir(OUT)):
    path = f"{OUT}/{f}"
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            print(f, "zip:", [(n.filename, n.file_size) for n in z.infolist()][:5])
            with z.open(z.infolist()[0]) as fh: head = fh.read(1500)
    else:
        head = open(path, "rb").read(1500)
    print(f, "head:", head[:1500].decode("utf-8", "replace").splitlines()[:3], flush=True)
