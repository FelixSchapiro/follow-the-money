"""Missouri Ethics Commission: save the campaign finance "Export to CSV" files (reports filed 2011 on), one file per
report type and year, as states/mo/<type>_<year>.parquet. It fills in the Commission's own export form (a plain
ASP.NET form) for each type and year in turn, slowly. Missouri law bars commercial use of these records; this project
is non-commercial.

Stopped Dec 24, 2026: after two files the Commission's site answered with a bot-protection page ("Pardon Our
Interruption") and then refused every request, so the weekly workflow was removed. Not to be run again unless the
Commission offers a download that allows it."""
import html, os, re, sys, time, duckdb, requests
URL = "https://mec.mo.gov/MEC/Campaign_Finance/CF_ContrCSV.aspx"
OUT = "states/mo"; os.makedirs(OUT, exist_ok=True)
TYPES = {"CD1_A": "contrib", "CD1_B": "nonitem", "CD1A": "fundraiser", "CD1_C": "loan_small", "CD1B1_A": "loan",
         "CD3_A": "exp_small", "CD3_B": "exp", "CD3_C": "contrib_made", "CD1B2_A": "loan_pay", "summary": "summary",
         "CommitteeData": "committee"}
s = requests.Session(); s.headers["User-Agent"] = "va-follow-the-money/1.0 (personal, non-commercial open-data project)"

def form(text):
    """Every input and select of the page's form, with its current value."""
    f = {}
    for m in re.finditer(r'<input[^>]*>', text, re.I):
        tag = m.group(0); n = re.search(r'name="([^"]+)"', tag); ty = (re.search(r'type="([^"]+)"', tag) or [None, "text"])[1].lower()
        if n and ty not in ("submit", "button", "image", "checkbox", "radio"):
            v = re.search(r'value="([^"]*)"', tag); f[html.unescape(n.group(1))] = html.unescape(v.group(1)) if v else ""
    for m in re.finditer(r'<select[^>]*name="([^"]+)"[^>]*>(.*?)</select>', text, re.I | re.S):
        sel = re.search(r'<option[^>]*selected[^>]*value="([^"]*)"', m.group(2)) or re.search(r'<option[^>]*value="([^"]*)"', m.group(2))
        f[html.unescape(m.group(1))] = html.unescape(sel.group(1)) if sel else ""
    return f

r = s.get(URL, timeout=120); r.raise_for_status(); page = r.text
sels = re.findall(r'<select[^>]*name="([^"]+)"', page)
btn = re.search(r'<input[^>]*type="submit"[^>]*value="Export to CSV"[^>]*>', page) or re.search(r'<input[^>]*value="Export to CSV"[^>]*type="submit"[^>]*>', page)
bname = html.unescape(re.search(r'name="([^"]+)"', btn.group(0)).group(1))
tsel, ysel = sels[0], sels[1]
years = [y for y in re.findall(r'<option[^>]*value="(\d{4})"', page)]
print("form fields:", sels, bname, "years", years, flush=True)
only = sys.argv[1:]; con = duckdb.connect(); failed = 0
for yr in years:
    if only and yr not in only: continue
    for val, name in TYPES.items():
        path = f"/tmp/mo_{name}_{yr}.csv"
        for attempt in range(3):
            try:
                g = s.get(URL, timeout=120); f = form(g.text)
                # choosing the year posts the form back once (it fills the report list), as the page itself does
                f[tsel] = val; f[ysel] = yr; f["__EVENTTARGET"] = ysel; f["__EVENTARGUMENT"] = ""
                p1 = s.post(URL, data=f, timeout=300); f = form(p1.text); f[tsel] = val; f[ysel] = yr
                f["__EVENTTARGET"] = ""; f["__EVENTARGUMENT"] = ""; f[bname] = "Export to CSV"
                with s.post(URL, data=f, timeout=1800, stream=True) as d:
                    d.raise_for_status()
                    ct = d.headers.get("content-type", "")
                    if "html" in ct: raise RuntimeError("got a page, not a file: " + re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", d.text))[:300])
                    with open(path, "wb") as out:
                        for chunk in d.iter_content(1 << 20): out.write(chunk)
                break
            except Exception as e:
                print(f"{name} {yr}: try {attempt+1} failed ({type(e).__name__}: {str(e)[:300]})", flush=True); time.sleep(30)
        else:
            failed += 1; continue
        u8 = path + ".u8"
        with open(path, "rb") as fsrc, open(u8, "wb") as gdst:
            for line in fsrc: gdst.write(line.decode("cp1252", "replace").encode("utf-8"))
        try:
            con.execute(f"""copy (select * from read_csv('{u8}', all_varchar=true, header=true, strict_mode=false, null_padding=true))
                to '{OUT}/{name}_{yr}.parquet' (format parquet, compression zstd)""")
            n = con.execute(f"select count(*) from '{OUT}/{name}_{yr}.parquet'").fetchone()[0]
        except Exception as e:
            n = f"unreadable ({str(e)[:150]})"; failed += 1
        if yr in (years[0], "2024"):
            print(f"   head {name}: {open(u8, encoding='utf-8').readline()[:700].strip()}", flush=True)
        print(f"{name} {yr}: {os.path.getsize(path)//1000} KB, {n} rows", flush=True)
        os.remove(path); os.remove(u8); time.sleep(5)
raise SystemExit(1 if failed else 0)
