"""North Carolina has no bulk download, so this saves its whole transaction record through the
State Board's own search page, one week at a time, and keeps each finished month as
nc_YYYY-MM.csv.gz on the nc-data release. Each run picks up where the last stopped.
Months older than 90 days are kept once saved; newer ones are re-saved weekly for late filings."""
import datetime as dt, glob, gzip, json, os, shutil, subprocess, sys, time
sys.path.insert(0, os.path.dirname(__file__))
from nc_export import export
from playwright.sync_api import sync_playwright

REL, START = "nc-data", dt.date(1995, 1, 1)
budget = float(os.environ.get("NC_BUDGET_MINUTES", "320")) * 60
t0 = time.time()

def assets():
    out = subprocess.run(["gh", "release", "view", REL, "--json", "assets"], capture_output=True, text=True)
    if out.returncode:
        subprocess.run(["gh", "release", "create", REL, "--title", "North Carolina data",
                        "--notes", "North Carolina transactions, saved month by month from the State Board's transaction search export."], check=True)
        return {}
    return {a["name"]: a["updatedAt"] for a in json.loads(out.stdout)["assets"]}

def months():
    today = dt.date.today(); m = START
    while m <= today:
        yield m
        m = (m.replace(day=28) + dt.timedelta(days=4)).replace(day=1)

have = assets(); today = dt.date.today()
todo = []
for m in months():
    name = f"nc_{m:%Y-%m}.csv.gz"
    recent = (today - m).days < 90
    if name not in have:
        todo.append(m)
    elif recent and (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(have[name].replace("Z", "+00:00"))).days >= 6:
        todo.append(m)
print(f"{len(todo)} months to save; first {todo[:1]}", flush=True)

done = 0
with sync_playwright() as p:
    b = p.chromium.launch(); page = b.new_page(accept_downloads=True)
    for m in todo:
        if time.time() - t0 > budget: break
        end = min(today, (m.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1))
        work = f"/tmp/nc/{m:%Y-%m}"; shutil.rmtree(work, ignore_errors=True); os.makedirs(work)
        d, ok, rows = m, True, 0
        while d <= end:
            d2 = min(end, d + dt.timedelta(days=6))
            path = os.path.join(work, f"{d}.csv")
            for attempt in range(3):
                try:
                    rows += export(page, d, d2, path); break
                except Exception as e:
                    print(f"  {d} to {d2}: try {attempt+1} failed ({type(e).__name__})", flush=True)
                    time.sleep(90 * (attempt + 1))
            else:
                ok = False; break
            time.sleep(15)   # be gentle with the State Board's server
            d = d2 + dt.timedelta(days=1)
        if not ok:
            print(f"{m:%Y-%m}: stopped after repeated errors; will retry next run", flush=True); break
        out = f"/tmp/nc_{m:%Y-%m}.csv.gz"
        with gzip.open(out, "wt", encoding="utf-8") as g:
            first = True
            for f in sorted(glob.glob(work + "/*.csv")):
                lines = open(f, encoding="utf-8-sig", errors="replace").read().splitlines(True)
                if not lines: continue
                g.writelines(lines if first else lines[1:]); first = False
        subprocess.run(["gh", "release", "upload", REL, out, "--clobber"], check=True)
        done += 1
        print(f"{m:%Y-%m}: {rows} rows saved ({time.time()-t0:.0f}s so far)", flush=True)
    b.close()
print(json.dumps({"months_saved": done, "months_left": len(todo) - done}))
