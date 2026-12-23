"""Pull every committee's Statement of Organization from SBE's campaign finance site.

The CSV download center has no treasurer or officer data; those are only on each
committee's Statement of Organization (a PDF). This job:
  1. walks the public committee list (10 per page) to get each committee's id,
  2. downloads the statement PDFs it has not fetched yet, or fetched longest ago,
     converts each to text with pdftotext, and keeps the text,
  3. writes registry.jsonl.gz (one line per committee) for the build to parse.
Requests are paced and sent with an honest user agent. State is kept in a GitHub
release so each run picks up where the last stopped.
"""
import gzip, html, json, os, re, subprocess, sys, time, datetime

UA = "va-follow-the-money/1.0 (personal open-data project)"
LIST = "https://cfreports.elections.virginia.gov/?page={}"
PDF = "https://cf.elections.virginia.gov/Printable/StatementOfOrganization/{}/pdf/cfreports"
OUT = "registry.jsonl.gz"
BUDGET = float(os.environ.get("BUDGET_MINUTES", "300")) * 60   # for statements, after the list
REFRESH_DAYS = float(os.environ.get("REFRESH_DAYS", "7"))
PAUSE = float(os.environ.get("PAUSE", "0.6"))
t0 = time.time()

def get(url, binary=False):
    for i in range(4):
        r = subprocess.run(["curl", "-sS", "-L", "--max-time", "90", "-A", UA, "-w", "\n%{http_code}", url], capture_output=True)
        body, _, code = r.stdout.rpartition(b"\n")
        if code == b"200":
            return body if binary else body.decode("utf-8", "replace")
        time.sleep(5 * (i + 1))
    print("failed", url, code, r.stderr[:200], flush=True)
    return None

def redact(txt):
    """Voter ID, taxpayer ID and SSN-shaped numbers are government ID numbers: never stored or republished."""
    lines = txt.split("\n")
    for i, ln in enumerate(lines):
        if "Voter Identification" in ln or "Voter ID" in ln:
            for j in range(i - 1, max(-1, i - 4), -1):
                if lines[j].strip():
                    lines[j] = re.sub(r"(?<!\d)\d[\d -]{4,14}\d(?!\d)", "[voter ID withheld]", lines[j])
                    break
            lines[i] = re.sub(r"(?<!\d)\d{6,}(?!\d)", "[voter ID withheld]", lines[i])
        if "Taxpayer" in ln or "Tax ID" in ln or "EIN" in ln.split():
            for j in range(max(0, i - 3), min(len(lines), i + 4)):
                lines[j] = re.sub(r"(?<![\d-])\d{2}[- ]?\d{7}(?![\d-])", "[tax ID withheld]", lines[j])
    txt = "\n".join(lines)
    txt = re.sub(r"(?<![\d-])\d{2}-\d{7}(?![\d-])", "[tax ID withheld]", txt)              # EIN anywhere
    txt = re.sub(r"(?<![\d-])\d{3}-\d{2}-\d{4}(?![\d-])", "[number withheld]", txt)       # SSN-shaped anywhere
    # Any other bare 9-digit number: Virginia voter IDs are 9 digits and some forms print them with the label on
    # another line (next to the email). A ZIP+4 written without its dash is lost too, which is a small price.
    return re.sub(r"(?<![\d-])\d{9}(?![\d-])", "[number withheld]", txt)

def now():
    return datetime.datetime.utcnow().replace(microsecond=0).isoformat() + "Z"

recs = {}
if os.path.exists(OUT):
    with gzip.open(OUT, "rt") as fh:
        for line in fh:
            r = json.loads(line)
            if r.get("text"):
                r["text"] = redact(r["text"])
            recs[r["guid"]] = r
print("known statements", len(recs), flush=True)

# 1. committee list
row_re = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S)
cell_re = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
guid_re = re.compile(r"/Committee/Index/([0-9a-fA-F-]{36})")
strip = lambda s: html.unescape(re.sub(r"<[^>]+>", " ", s)).strip() and re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()
listed, page, pages = {}, 1, None
while True:
    h = get(LIST.format(page))
    if h is None:
        break
    if pages is None:
        m = re.search(r"Page\s+\d+\s+of\s+(\d+)", html.unescape(re.sub(r"<[^>]+>", " ", h))); pages = int(m.group(1)) if m else 3000
        print("list pages", pages, flush=True)
    n = 0
    for row in row_re.findall(h):
        g = guid_re.search(row)
        if not g:
            continue
        cells = [strip(c) or "" for c in cell_re.findall(row)]
        listed[g.group(1).lower()] = {"name": cells[0] if cells else "", "candidate": cells[1] if len(cells) > 1 else "",
                                      "type": cells[2] if len(cells) > 2 else ""}
        n += 1
    if page >= pages or n == 0:
        break
    page += 1
    time.sleep(PAUSE)
print("listed committees", len(listed), "in", round(time.time() - t0), "s", flush=True)
for g, info in listed.items():
    r = recs.setdefault(g, {"guid": g})
    r.update(info); r["listed"] = now()

# 2. statements: never fetched first, then oldest
def age(r):
    f = r.get("fetched")
    return 1e12 if not f else (datetime.datetime.utcnow() - datetime.datetime.fromisoformat(f.rstrip("Z"))).total_seconds()
todo = sorted((r for r in recs.values() if r["guid"] in listed and age(r) > REFRESH_DAYS * 86400), key=age, reverse=True)
print("statements to fetch", len(todo), flush=True)
done = fails = 0
t1 = time.time()
for r in todo:
    if time.time() - t1 > BUDGET:
        break
    pdf = get(PDF.format(r["guid"]), binary=True)
    if pdf is None or not pdf.startswith(b"%PDF"):
        fails += 1; r["fetch_error"] = now()
    else:
        txt = redact(subprocess.run(["pdftotext", "-layout", "-", "-"], input=pdf, capture_output=True).stdout.decode("utf-8", "replace"))
        r.update(text=txt, fetched=now(), pdf_bytes=len(pdf)); r.pop("fetch_error", None)
        done += 1
    if (done + fails) % 250 == 0:
        print("progress", done, "fetched,", fails, "failed,", round((time.time() - t0) / 60), "min", flush=True)
    time.sleep(PAUSE)

with gzip.open(OUT + ".tmp", "wt") as fh:
    for r in recs.values():
        fh.write(json.dumps(r) + "\n")
os.replace(OUT + ".tmp", OUT)
have = sum(1 for r in recs.values() if r.get("text"))
print(json.dumps({"listed": len(listed), "fetched_now": done, "failed_now": fails, "with_statement": have,
                  "still_missing": sum(1 for g in listed if not recs[g].get("text")), "minutes": round((time.time() - t0) / 60)}), flush=True)
