"""Write pub/index.html: a list of the published states with their record counts."""
import json, os, re, sys, html
NAMES = {"ca": "California", "co": "Colorado", "hi": "Hawaii", "il": "Illinois", "in": "Indiana", "mn": "Minnesota",
         "ne": "Nebraska", "nm": "New Mexico", "ok": "Oklahoma", "pa": "Pennsylvania", "tx": "Texas", "wa": "Washington", "mi": "Michigan", "nc": "North Carolina", "ga": "Georgia"}
pub = sys.argv[1]
# The year each state's records really start, as the site itself says (a few stray older dates are typos in filings).
SINCE = dict(re.findall(r'^\s+([a-z]{2}): \{[^\n]*?since: "(\d{4})"', open(os.path.join(os.path.dirname(__file__), "..", "web", "src", "app.js")).read(), re.M))
rows = []
for st in sorted(d for d in os.listdir(pub) if os.path.isdir(os.path.join(pub, d))):
    try:
        m = json.load(open(os.path.join(pub, st, "data", "meta.json")))
    except Exception:
        continue
    recs = sum(m.get("counts", {}).values())
    span = f"{SINCE[st]} to today" if st in SINCE else ""
    rows.append(f'<a class="st" href="{st}/"><b>{html.escape(NAMES.get(st, st.upper()))}</b>'
                f'<span>{recs:,} records · {m.get("committees", 0):,} committees</span><span>{span}</span></a>')
page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Follow the Money: state campaign finance</title>
<style>body{{font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;margin:0;background:#f5f6f8;color:#1f2937}}
.w{{max-width:1040px;margin:0 auto;padding:32px 20px}}h1{{margin:0 0 6px;font-size:30px}}p{{color:#4b5563;margin:0 0 24px}}
.g{{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:14px}}
.st{{display:flex;flex-direction:column;gap:2px;background:#fff;border:1px solid #e5e7eb;border-radius:12px;padding:16px;text-decoration:none;color:inherit}}
.st:hover{{border-color:#0f766e}}.st b{{font-size:18px;color:#0f766e}}.st span{{font-size:13px;color:#6b7280}}
footer{{margin-top:28px;font-size:13px;color:#6b7280}}a{{color:#0f766e}}</style></head><body><div class="w">
<h1>Follow the Money</h1><p>Every campaign finance record each state publishes for bulk download, searchable by committee, donor and vendor. Nothing filtered out.
Virginia is at <a href="https://felixschapiro.com/follow-the-money/">felixschapiro.com/follow-the-money</a>.</p>
<div class="g">{''.join(rows)}</div><footer>Personal project, not official. Data from each state's campaign finance agency.</footer></div></body></html>"""
open(os.path.join(pub, "index.html"), "w").write(page)
print("index:", len(rows), "states")
