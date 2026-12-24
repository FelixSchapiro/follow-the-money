set -x
pip install -q playwright && python3 -m playwright install --with-deps chromium >/dev/null
python3 scripts/states/nc_export.py 2024-10-01 2024-10-07 /tmp/nc 7
python3 scripts/states/nc_export.py 2024-10-08 2024-10-08 /tmp/nc 1
ls -la /tmp/nc; head -c 1500 /tmp/nc/*10-08*.csv; echo; python3 -c "
import csv,glob
for f in sorted(glob.glob('/tmp/nc/*.csv')):
  r=list(csv.reader(open(f,encoding='utf-8-sig',errors='replace'))); print(f,len(r)-1, r[0] if r else None)"
