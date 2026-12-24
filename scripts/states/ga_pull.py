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
    pass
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

# The files are Windows-1252 text with some unescaped quote marks and a few line breaks inside
# unquoted fields. Each is repaired into clean UTF-8 CSV and saved as Parquet. Investment files
# list account numbers, so they are not kept.
import csv, io, duckdb
ZIP = re.compile(r'(^|,)="([^"\n]*)"(?=,|\r?$)', re.M)
INNER = re.compile(r'(?<=[^,\n\r"])"(?=[^,\n\r"])')
START = re.compile(r'^\d+,')
def fields(s): return next(csv.reader([s]), [])
def repair(src, dst):
    s = open(src, encoding="cp1252", errors="replace").read().lstrip("\ufeff").replace("\r\n", "\n")
    s = INNER.sub('""', ZIP.sub(r"\1\2", s))
    lines = s.split("\n"); head = fields(lines[0]); n = len(head); out = bad = 0
    with open(dst, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f); w.writerow([h.strip() for h in head]); i = 1
        while i < len(lines):
            buf = lines[i]; i += 1
            if not buf.strip(): continue
            row = fields(buf)
            while len(row) < n and i < len(lines) and not (START.match(lines[i]) and len(fields(lines[i])) >= n - 2):
                buf += " " + lines[i]; i += 1; row = fields(buf)
            if len(row) != n: bad += 1; row = (row + [""] * n)[:n]
            w.writerow(row); out += 1
    return out, bad
for f in sorted(os.listdir(OUT)):
    kind, ext = os.path.splitext(f)
    if kind.startswith("investments") or ext != ".csv": continue
    fixed = f"/tmp/{kind}.csv"; rows, bad = repair(f"{OUT}/{f}", fixed)
    duckdb.sql(f"""copy (select * from read_csv('{fixed}', all_varchar=true, delim=',', quote='"', escape='"', header=true))
                   to 'states/ga/{kind}.parquet' (format parquet, compression zstd)""")
    print(f"{kind}: {rows} rows, {bad} uneven", flush=True)
for f in os.listdir(OUT):
    if f.startswith("investments"): os.remove(f"{OUT}/{f}")
