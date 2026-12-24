import re, requests, sys
s = requests.Session(); s.headers["User-Agent"] = "follow-the-money research (public records)"
B = "https://cf.ncsbe.gov/CFTxnLkup/"
r = s.get(B + "AdvancedSearch", timeout=60); print("GET", r.status_code, len(r.text))
html = r.text
for f in re.findall(r"<form[^>]*>", html): print("FORM", f)
names = sorted(set(re.findall(r'name="([^"]+)"', html))); print("NAMES", names)
for m in re.findall(r'<input[^>]+type="(?:hidden|checkbox|radio|text)"[^>]*>', html)[:80]: print("IN", m[:200])
for src in re.findall(r'<script[^>]+src="([^"]+)"', html): print("SCRIPT", src)
for m in re.findall(r"[^\n]{0,120}handler=[^\n]{0,120}", html): print("HANDLER", m.strip()[:250])
open("/tmp/nc_adv.html","w").write(html)
