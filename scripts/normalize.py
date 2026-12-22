"""Copy raw/ CSVs to norm/ as clean UTF-8 CSV.

Two problems in SBE's files are fixed here so that no row is lost or misread:
1. Encoding: most rows are UTF-8, some are Windows-1252. Each line is decoded on its own.
2. Quotes: SBE wraps every field in double quotes but doesn't escape quotes inside a value
   (for example "Robert "Bob" Smith"). A standard CSV reader then shifts that row's columns.
   For files written this way, a record is rebuilt by splitting on the "," separator; when a
   value itself contains "," the split that best fits each column's expected format is chosen.
"""
import os, glob, json, re, csv, io, itertools

src, dst = "raw", "norm"
stats = {"files": 0, "encoding_fixed_lines": 0, "quote_fixed_rows": 0, "merged_rows": 0, "unresolved_rows": 0, "detail": []}

def decode(data):
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    try:
        return data.decode("utf-8"), 0
    except UnicodeDecodeError:
        parts, fixed = [], 0
        for line in data.split(b"\n"):
            try:
                parts.append(line.decode("utf-8"))
            except UnicodeDecodeError:
                parts.append(line.decode("cp1252", errors="replace"))
                fixed += 1
        return "\n".join(parts), fixed

def validator(col):
    c = col.lower()
    if c == "reportuid" or c == "accountid":
        return lambda v: v == "" or re.fullmatch(r"\{[0-9A-Fa-f-]{36}\}", v) is not None
    if c.endswith("id") and c != "fecnumber":
        return lambda v: v == "" or re.fullmatch(r"-?\d+", v) is not None
    if c.startswith("is") or c in ("noactivity",):
        return lambda v: v in ("", "True", "False")
    if "date" in c:
        return lambda v: v == "" or re.fullmatch(r"\d{1,4}[/-]\d{1,2}[/-]\d{1,4}( [\d:.]+( [AP]M)?)?", v) is not None
    if c in ("amount", "totaltodate", "loanbalance") or c.endswith("total") or c.endswith("count") or "balance" in c or c.startswith("schedule") and c.endswith(("total", "count")):
        return lambda v: v == "" or re.fullmatch(r"-?\$?[\d,]*\.?\d*", v) is not None
    if c in ("statecode", "lenderstate", "coborrowerstate"):
        return lambda v: len(v) <= 3
    if "zip" in c:
        return lambda v: len(v) <= 12
    return lambda v: True

def repair(text, path):
    lines = text.split("\n")
    header_line = lines[0].rstrip("\r")
    header = next(csv.reader([header_line]))
    n = len(header)
    checks = [validator(h) for h in header]
    out = io.StringIO()
    w = csv.writer(out, quoting=csv.QUOTE_ALL, lineterminator="\n")
    w.writerow(header)
    fixed = merged = unresolved = 0
    buf = None
    def emit(record):
        nonlocal fixed, merged, unresolved
        body = record[1:-1] if record.startswith('"') and record.endswith('"') else record
        parts = body.split('","')
        if len(parts) == n:
            row = parts
        elif len(parts) > n:
            extra = len(parts) - n
            best, best_score = None, -1
            joins = range(len(parts) - 1)
            combos = itertools.combinations(joins, extra) if extra <= 3 else []
            for combo in combos:
                row, i = [], 0
                cur = parts[0]
                for j in range(1, len(parts)):
                    if (j - 1) in combo:
                        cur += '","' + parts[j]
                    else:
                        row.append(cur); cur = parts[j]
                row.append(cur)
                score = sum(chk(v) for chk, v in zip(checks, row))
                if score > best_score:
                    best, best_score = row, score
            if best is None:
                best = parts[:n - 1] + ['","'.join(parts[n - 1:])]
                unresolved += 1
            row = best
            merged += 1
        else:
            row = parts + [""] * (n - len(parts))
            unresolved += 1
        if '"' in "".join(row):
            fixed += 1
        w.writerow(row)
    for raw_line in lines[1:]:
        line = raw_line.rstrip("\r")
        if buf is None:
            if line == "":
                continue
            buf = line
        else:
            buf += "\n" + line
        body = buf[1:-1] if buf.startswith('"') and buf.endswith('"') and len(buf) > 1 else None
        if body is not None and len(body.split('","')) >= n:
            emit(buf); buf = None
        elif buf.count("\n") > 50:
            emit(buf); buf = None
    if buf:
        emit(buf)
    return out.getvalue(), fixed, merged, unresolved

for path in sorted(glob.glob(f"{src}/*/*.csv")):
    out_path = os.path.join(dst, os.path.relpath(path, src))
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    text, enc_fixed = decode(open(path, "rb").read())
    stats["encoding_fixed_lines"] += enc_fixed
    q_fixed = merged = unresolved = 0
    if text.startswith('"') and text.split("\n", 1)[0].rstrip("\r").endswith('"'):
        text, q_fixed, merged, unresolved = repair(text, path)
    stats["quote_fixed_rows"] += q_fixed
    stats["merged_rows"] += merged
    stats["unresolved_rows"] += unresolved
    if enc_fixed or q_fixed or merged or unresolved:
        stats["detail"].append([os.path.relpath(path, src), enc_fixed, q_fixed, merged, unresolved])
    with open(out_path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    stats["files"] += 1
print(json.dumps({k: v for k, v in stats.items() if k != "detail"}))
json.dump(stats, open("normalize-stats.json", "w"))
