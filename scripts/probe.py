"""One-off probe of SBE's campaign finance download center.
Prints folder listings, file sizes, CSV headers and row counts only (no record contents)."""
import re, sys, time, urllib.request, csv, io

BASE = "https://apps.elections.virginia.gov/SBE_CSV/CF/"
UA = "va-follow-the-money/0.1 (personal open-data project; github.com/FelixSchapiro)"

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()

root = get(BASE).decode("utf-8", "replace")
folders = re.findall(r'href="(/SBE_CSV/CF/[^"]+/)"', root)
print("FOLDERS", len(folders), folders[:3], folders[-3:])

for name in sys.argv[1:]:
    url = BASE + name + "/"
    html = get(url).decode("utf-8", "replace")
    print("\n==", name)
    # IIS listing lines: date time size <A HREF="...">name</A>
    for m in re.finditer(r'(\d+/\d+/\d+\s+\d+:\d+\s+[AP]M)\s+(\d+|&lt;dir&gt;)\s+<A HREF="([^"]+)">', html, re.I):
        print("  ", m.group(1), m.group(2), m.group(3))
    files = re.findall(r'<A HREF="(/SBE_CSV/CF/[^"]+\.csv)"', html, re.I)
    for f in files:
        time.sleep(1)
        data = get("https://apps.elections.virginia.gov" + f)
        text = data.decode("utf-8-sig", "replace")
        rows = list(csv.reader(io.StringIO(text)))
        print("   FILE", f.rsplit("/",1)[-1], "bytes", len(data), "rows", len(rows)-1)
        print("   HEADER", rows[0] if rows else None)
    time.sleep(2)
