pip install -q playwright && python3 -m playwright install --with-deps chromium >/dev/null
NC_BUDGET_MINUTES=9 python3 scripts/states/nc_export.py 2024-10-01 2024-10-07 /tmp/ncd 1
