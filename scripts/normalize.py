"""Copy raw/ CSVs to norm/ as UTF-8. SBE files are mostly UTF-8 but some rows are Windows-1252.
Each line is decoded as UTF-8 when valid and as Windows-1252 otherwise, so no row is dropped."""
import os, sys, glob, json
src, dst = "raw", "norm"
stats = {"files": 0, "fixed_lines": 0, "fixed_files": []}
for path in sorted(glob.glob(f"{src}/*/*.csv")):
    out = os.path.join(dst, os.path.relpath(path, src))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    data = open(path, "rb").read()
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        parts, fixed = [], 0
        for line in data.split(b"\n"):
            try:
                parts.append(line.decode("utf-8"))
            except UnicodeDecodeError:
                parts.append(line.decode("cp1252", errors="replace"))
                fixed += 1
        text = "\n".join(parts)
        stats["fixed_lines"] += fixed
        stats["fixed_files"].append([os.path.relpath(path, src), fixed])
    with open(out, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    stats["files"] += 1
print(json.dumps({"files": stats["files"], "fixed_lines": stats["fixed_lines"], "fixed_files": len(stats["fixed_files"])}))
json.dump(stats, open("normalize-stats.json", "w"))
