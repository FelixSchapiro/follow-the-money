set -x
pip install -q playwright && python3 -m playwright install --with-deps chromium >/dev/null
python3 scripts/states/nc_export.py 2024-10-01 2024-10-07 /tmp/ncd 1
python3 scripts/states/nc_export.py 2024-10-01 2024-10-31 /tmp/ncm 31
python3 scripts/states/nc_export.py 1990-01-01 1999-12-31 /tmp/nco 3652
