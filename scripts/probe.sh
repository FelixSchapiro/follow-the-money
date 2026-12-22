#!/usr/bin/env bash
# Probe SBE's download center: listings, sizes, CSV headers and row counts only.
set -u
UA="va-follow-the-money/0.1 (personal open-data project)"
B=https://apps.elections.virginia.gov
echo "=== robots"; curl -sS -m 60 -A "$UA" $B/robots.txt | head -30
for f in "$@"; do
  echo; echo "=== $f"
  curl -sS -m 60 -A "$UA" "$B/SBE_CSV/CF/$f/" > list.html
  sed 's/<br>/\n/gI' list.html | grep -iE 'href=' | sed -E 's/<[^>]+>//g' | sed 's/&lt;dir&gt;/<dir>/' | head -40
  for p in $(grep -oiE 'href="[^"]+\.csv"' list.html | sed -E 's/href="//I; s/"$//'); do
    sleep 1
    curl -sS -m 300 -A "$UA" "$B$p" -o f.csv
    echo "FILE $(basename "$p") bytes=$(stat -c %s f.csv) lines=$(wc -l < f.csv)"
    echo "HEADER $(head -1 f.csv | tr -d '\r' | sed 's/^\xEF\xBB\xBF//')"
  done
  sleep 2
done
