"""Find rows whose field count doesn't match the header (masked: letters->a, digits->9)."""
import csv, glob, re, sys, collections
csv.field_size_limit(10**9)
mask = lambda s: re.sub(r"[0-9]", "9", re.sub(r"[A-Za-z]", "a", s))
for pat in sys.argv[1:]:
    for path in sorted(glob.glob(pat)):
        with open(path, encoding="utf-8", newline="") as fh:
            r = csv.reader(fh)
            head = next(r)
            bad = collections.Counter(); ex = {}
            n = 0
            for row in r:
                n += 1
                if len(row) != len(head):
                    bad[len(row)] += 1
                    ex.setdefault(len(row), row)
            if bad:
                print(path, "rows", n, "header", len(head), "bad", dict(bad))
                for k, row in list(ex.items())[:2]:
                    print("   ", k, [mask(x)[:30] for x in row])
