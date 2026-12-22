#!/usr/bin/env bash
# Download SBE campaign finance CSVs into raw/<folder>/.
# Usage: fetch.sh [full]   (full = re-download every folder; default = newest 3 monthly folders plus any missing)
set -euo pipefail
UA="va-follow-the-money/1.0 (personal open-data project)"
B=https://apps.elections.virginia.gov
MODE="${1:-incremental}"
mkdir -p raw
curl -sS --fail -m 120 -A "$UA" "$B/SBE_CSV/CF/" > raw/_root.html
FOLDERS=$(grep -oiE 'href="/SBE_CSV/CF/[^"/]+/"' raw/_root.html | sed -E 's#.*/CF/([^/]+)/"#\1#' | sort -u)
RECENT=$(printf '%s\n' $FOLDERS | grep -E '^[0-9]{4}_[0-9]{2}$' | sort | tail -3)
n=0
for f in $FOLDERS; do
  need=0
  [ "$MODE" = full ] && need=1
  [ -f "raw/$f/.done" ] || need=1
  if printf '%s\n' $RECENT | grep -qx "$f"; then need=1; fi
  [ $need = 1 ] || continue
  tmp="raw/.tmp_$f"; rm -rf "$tmp"; mkdir -p "$tmp"
  curl -sS --fail -m 120 -A "$UA" "$B/SBE_CSV/CF/$f/" > "$tmp/_list.html"
  for p in $(grep -oiE 'href="[^"]+\.csv"' "$tmp/_list.html" | sed -E 's/^href="//I; s/"$//'); do
    name=$(basename "$p")
    for try in 1 2 3; do
      if curl -sS --fail -m 900 -A "$UA" "$B$p" -o "$tmp/$name"; then break; fi
      echo "retry $f/$name"; sleep 10
    done
    sleep 0.5
  done
  rm -rf "raw/$f"; mv "$tmp" "raw/$f"; touch "raw/$f/.done"; n=$((n+1))
done
echo "fetched $n folders; total $(du -sh raw | cut -f1)"
