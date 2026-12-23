"""Read SBE Statements of Organization (pdftotext -layout text) into structured records.

The forms print each value on a line and its label on the line below, in the same
columns. This reader finds label lines, takes the values above them column by column,
and groups them into sections (committee, candidate, treasurer, custodian, bank, ...).
Anything it cannot place still shows on the site in the full statement text, so
nothing SBE published is dropped (other than government ID numbers, which the pull
job withholds before storing).
"""
import re


def redact(txt):
    """Voter ID, taxpayer ID and SSN-shaped numbers are government ID numbers: never stored or republished."""
    lines = txt.split("\n")
    for i, ln in enumerate(lines):
        if "Voter Identification" in ln or "Voter ID" in ln:
            for j in range(i - 1, max(-1, i - 4), -1):
                if lines[j].strip():
                    lines[j] = re.sub(r"(?<!\d)\d[\d -]{4,14}\d(?!\d)", "[voter ID withheld]", lines[j])
                    break
            lines[i] = re.sub(r"(?<!\d)\d{6,}(?!\d)", "[voter ID withheld]", lines[i])
        if "Taxpayer" in ln or "Tax ID" in ln or "EIN" in ln.split():
            for j in range(max(0, i - 3), min(len(lines), i + 4)):
                lines[j] = re.sub(r"(?<![\d-])\d{2}[- ]?\d{7}(?![\d-])", "[tax ID withheld]", lines[j])
    txt = "\n".join(lines)
    txt = re.sub(r"(?<![\d-])\d{2}-\d{7}(?![\d-])", "[tax ID withheld]", txt)              # EIN anywhere
    txt = re.sub(r"(?<![\d-])\d{3}-\d{2}-\d{4}(?![\d-])", "[number withheld]", txt)       # SSN-shaped anywhere
    # Any other bare 9-digit number: Virginia voter IDs are 9 digits and some forms print them with the label on
    # another line (next to the email). A ZIP+4 written without its dash is lost too, which is a small price.
    return re.sub(r"(?<![\d-])\d{9}(?![\d-])", "[number withheld]", txt)

LABELS = [
    "Salutation", "Last Name", "First Name", "Middle Name", "Suffix",
    "Street Address/P.O. Box", "Street Address/PO Box", "Street Address (P.O. Boxes are not acceptable)",
    "Street Address (P.O. Boxes are Not Acceptable)", "Street Address (Business), City, State and Zip Code",
    "Street Address (Business), City, State and Zip", "Street Address (Residence)", "Street Address",
    "Residence Address", "Suite #", "Apt #", "City", "State", "Zip Code",
    "Email Address (*see instructions)", "Email Address", "Daytime Phone #", "Business Phone", "Fax",
    "Committee Website", "Campaign Website", "County or City of Residence", "Voter Identification #",
    "Office Sought", "District (if one)", "Political Party", "Year of Election", "Type of Election",
    "Name of Primary Financial Institution", "Name of Other Financial Institution (if applicable)",
    "Primary Bank Name or Depository", "Secondary Bank Name or Depository",
    "Full Name of Committee", "Name of Candidate Campaign Committee", "Full Name of Affiliated Organization",
    "Insert full name of committee (Acronyms must be spelled out)", "Full Name of Committee (Acronyms must be spelled out)",
    "Position or Title", "Full Name", "Title",
    "Indicate the Purpose of your Committee (e.g. Labor, Business, Health Care, etc.)",
    "Name of Agency", "Registration Number", "Name of Referendum Committee", "Name of Inaugural Committee",
]
LABELS.sort(key=len, reverse=True)
LABEL_RE = re.compile("(?<![A-Za-z])(?:" + "|".join(re.escape(l) for l in LABELS) + ")(?![A-Za-z])")

HEADERS = [
    ("committee", r"committee information|name of committee|committee mailing address|name of candidate campaign committee"),
    ("candidate", r"^candidate information"),
    ("election", r"^election information"),
    ("treasurer", r"^treasurer( information| and books information)?$"),
    ("custodian", r"principal custodian of the books"),
    ("bank", r"(campaign|committee) depository"),
    ("books", r"address where books are maintained"),
    ("affiliated", r"affiliated organization"),
    ("officers", r"additional officers"),
    ("supports", r"candidates? (this committee )?supports|candidate.s supported or opposed"),
    ("activity", r"^committee activity"),
    ("scope", r"area, scope and jurisdiction"),
    ("filing", r"^filing method"),
    ("agencies", r"other agency information"),
    ("signatures", r"^signatures$|statement of treasurer|^instructions for completing"),
]
GUTTER = [("custodian", r"custodian|principal"), ("treasurer", r"treasurer"), ("candidate", r"candidate"),
          ("books", r"books are|where books|maintained"), ("committee", r"committee"), ("election", r"election"), ("officers", r"officers")]
FIELD = {"Salutation": "salutation", "Last Name": "last", "First Name": "first", "Middle Name": "middle", "Suffix": "suffix",
         "Suite #": "suite", "Apt #": "suite", "City": "city", "State": "state", "Zip Code": "zip",
         "Daytime Phone #": "phone", "Business Phone": "phone", "Fax": "fax",
         "Committee Website": "website", "Campaign Website": "website",
         "County or City of Residence": "county", "Office Sought": "office", "District (if one)": "district",
         "Political Party": "party", "Year of Election": "year", "Type of Election": "election_type",
         "Position or Title": "title", "Title": "title", "Full Name": "name"}
CODE_RE = re.compile(r"\b(?:CC|PAC|PP|RC|IC|OSPC|SC|FPAC|BC|DC)-\d{2}-\d{3,6}\b")
DATE_RE = re.compile(r"\b\d{1,2}/\d{1,2}/\d{4}\b")


def field_name(label):
    if label in FIELD:
        return FIELD[label]
    l = label.lower()
    if l.startswith("email"): return "email"
    if "purpose" in l: return "purpose"
    if "business" in l: return "business_address"
    if "residence" in l: return "residence_address"
    if l.startswith("street address"): return "street"
    if "financial institution" in l or "bank name" in l:
        return "bank" if ("primary" in l) else "bank_other"
    if "affiliated" in l: return "name"
    if "name of" in l or "full name of committee" in l or "insert full name" in l: return "committee_name"
    if "purpose" in l: return "purpose"
    if "voter" in l: return None
    return re.sub(r"[^a-z]+", "_", l).strip("_")


def label_spans(line):
    return [(m.start(), m.group(0)) for m in LABEL_RE.finditer(line)]


def is_label_line(line):
    spans = label_spans(line)
    if not spans:
        return False
    first = spans[0][0]
    rest = LABEL_RE.sub("", line[first:]).strip()
    gutter = " ".join(line[:first].split())
    return not rest and len(gutter) <= 40


def gutter_only(line, col):
    return bool(line.strip()) and len(line.rstrip()) <= col - 4

def words(line):
    return [(m.start(), m.group(0)) for m in re.finditer(r"\S+(?: \S+)*", line)]


def split_values(value_line, spans):
    """Assign the value line's text runs to label columns (by index) by start position."""
    out = [""] * len(spans)
    starts = [s for s, _ in spans]
    for m in re.finditer(r"\S+(?: {1,2}\S+)*", value_line.replace("\uf0a8", " ")):
        pos, text = m.start(), m.group(0)
        if pos < starts[0] - 6:
            continue          # left gutter text
        k = 0
        for i, s in enumerate(starts):
            if pos >= s - 6:
                k = i
        out[k] = (out[k] + " " + text).strip()
    return out


def gutter_text(line, first_label_col):
    return line[:max(0, first_label_col - 2)].strip()


ADDR = {"street", "suite", "city", "state", "zip"}


def role_from_gutter(lines, i, col, window=(-2, 2)):
    best = None
    for k in range(max(0, i + window[0]), min(len(lines), i + window[1] + 1)):
        g = gutter_text(lines[k], col).lower()
        if not g:
            continue
        for r_, p in GUTTER:
            if re.search(p, g):
                d = abs(k - i)
                if best is None or d < best[0]:
                    best = (d, r_)
                break
    return best[1] if best else None


def addr_kind(lines, i, col):
    for k in range(max(0, i - 1), min(len(lines), i + 2)):
        g = gutter_text(lines[k], col).lower()
        if "business" in g: return "business"
        if "resid" in g: return "home"
    return None


def parse(text):
    text = text.replace("\uf0a8", " ")
    lines = [l.rstrip() for l in text.replace("\f", "\n").split("\n")]
    rec = {"blocks": [], "checked": [], "dates": {}, "supports": []}
    m = CODE_RE.search(text)
    rec["code"] = m.group(0) if m else None
    t = re.search(r"Statement of Organization\s*\n\s*(.+)", text)
    rec["form"] = t.group(1).strip().title() if t else None
    section = "committee"
    cur = None
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s:
            continue
        low = s.lower()
        if re.match(r"instructions for completing|^instructions$", low):
            break
        indent = len(ln) - len(ln.lstrip())
        if not is_label_line(ln) and indent >= 34:      # section titles are centred; values sit further left
            for sec, pat in HEADERS:
                if len(s) < 70 and re.search(pat, low):
                    section = sec; cur = None
                    break
        if section == "signatures":
            continue
        for mm in re.finditer(r"(?:^|\s)X\s{1,3}([A-Za-z][^\n]{1,90}?)(?=\s{3,}|$)", ln):
            opt = mm.group(1).strip()
            if not opt.lower().startswith("by checking"):
                rec["checked"].append({"section": section, "option": opt})
        if section == "activity" and "Date" in s and ":" in s:
            lab = s.split(":")[0].strip()
            d = DATE_RE.search(s.split(":", 1)[1])
            if not d:
                for j in (i - 1, i + 1):
                    if 0 <= j < len(lines) and DATE_RE.search(lines[j]) and ":" not in lines[j]:
                        d = DATE_RE.search(lines[j]); break
            if d:
                rec["dates"][lab] = d.group(0)
        if section == "supports" and not is_label_line(ln):
            if not re.search(r"full name and address|attach additional|office sought|supports or opposes|supported or opposed|indicate (any|all)|^virginia state board|^revised|^\(page|statement of organization|committee$", low):
                rec["supports"].append(" ".join(s.split()))
        if not is_label_line(ln):
            continue
        spans = label_spans(ln)
        col = spans[0][0]
        j = i - 1
        while j >= 0 and (not lines[j].strip() or gutter_only(lines[j], col) or re.match(r"^\s*X\s", lines[j])):
            j -= 1
        vline = lines[j] if j >= 0 else ""
        if j < 0 or is_label_line(vline) or (len(vline) - len(vline.lstrip()) >= 34 and any(len(vline.strip()) < 70 and re.search(p, vline.strip().lower()) for _, p in HEADERS)):
            vals = [""] * len(spans)
        else:
            vals = split_values(vline, spans)
        labs = [l for _, l in spans]
        person = "Last Name" in labs or "Full Name" in labs
        g_role = role_from_gutter(lines, i, col, (-2, 6) if person else (-1, 1))
        if person or cur is None or (g_role and g_role not in (cur["role"], "committee") and section not in ("bank", "scope")):
            role = section
            if g_role and (person or g_role != "committee"):
                role = g_role if g_role != "committee" else section
            if person and role == "treasurer" and section in ("treasurer", "custodian") and \
               any(b["role"] == "treasurer" and b.get("last") for b in rec["blocks"]) and g_role != "treasurer":
                role = "custodian"
            if not person and cur is not None and role == cur["role"]:
                pass
            else:
                cur = {"role": role}
                rec["blocks"].append(cur)
        kind = addr_kind(lines, i, col)
        seen = set()
        for lab, v in zip(labs, vals):
            f = field_name(lab)
            v = v.strip(" _")
            if not f or not v or set(v) <= set("_- ") or v.lower() == "n/a":
                continue
            if f in ("residence_address",):
                cur["_ctx"] = "home"; f = "home_street"
            elif f in ADDR:
                ctx = kind or cur.get("_ctx")
                if f in seen and f in ("city", "state"):
                    f = "other_" + f          # second City/State on one line (other bank)
                elif ctx:
                    f = ctx + "_" + f
                elif f in cur:
                    f = "2_" + f
            seen.add(field_name(lab))
            if field_name(lab) == "street" and kind:
                cur["_ctx"] = kind
            cur[f] = v
    out = []
    for b in rec["blocks"]:
        b = {k: v for k, v in b.items() if v and not k.startswith("_")}
        if len(b) <= 1:
            continue
        name = " ".join(x for x in [b.get("salutation"), b.get("first"), b.get("middle"), b.get("last"), b.get("suffix")] if x)
        if name:
            b["person"] = name
        out.append(b)
    rec["blocks"] = out
    def first(role, key):
        for b in out:
            if b["role"] == role and b.get(key):
                return b[key]
    rec["treasurer"] = first("treasurer", "person") or first("treasurer", "name")
    rec["custodian"] = first("custodian", "person")
    rec["candidate"] = first("candidate", "person")
    rec["bank"] = first("bank", "bank")
    rec["office"] = first("election", "office") or first("candidate", "office")
    rec["statement"] = "amended" if any(c["option"].upper().startswith("AMENDED") for c in rec["checked"]) else \
                       "new" if any(c["option"].upper().startswith("NEW") for c in rec["checked"]) else None
    m = re.search(r"Date Changes Took Effect.*\n\s*(\d{1,2}/\d{1,2}/\d{4})", text)
    rec["effective"] = m.group(1) if m else None
    return rec


ROLE_ORDER = ["candidate", "treasurer", "custodian", "officers", "committee", "affiliated", "election", "bank", "books", "agencies", "scope", "filing", "activity", "supports"]


def build(con, log, PQ, OUT, path="registry.jsonl.gz"):
    """Parse the pulled statements into pq/registry.parquet, registry_index.json and a people table for links."""
    import gzip, json, os
    if not os.path.exists(path):
        log("registry: no statements file, skipping")
        con.execute("create or replace table reg_people (code varchar, role varchar, name varchar, k varchar, zip5 varchar, email varchar)")
        return None
    rows, people = [], []
    with gzip.open(path, "rt") as fh:
        for line in fh:
            r = json.loads(line)
            if not r.get("text"):
                continue
            r["text"] = redact(r["text"])      # never publish ID numbers, whatever the stored copy holds
            try:
                p = parse(r["text"])
            except Exception as e:  # keep going; the raw text still shows
                p = {"blocks": [], "checked": [], "dates": {}, "supports": [], "code": None, "parse_error": str(e)}
            code = p.get("code")
            comm = next((b for b in p["blocks"] if b["role"] == "committee"), {})
            rows.append({
                "code": code, "guid": r["guid"], "name": r.get("name"), "type": r.get("type"), "listed_candidate": r.get("candidate"),
                "form": p.get("form"), "statement": p.get("statement"), "effective": p.get("effective"),
                "treasurer": p.get("treasurer"), "custodian": p.get("custodian"), "candidate": p.get("candidate"),
                "bank": p.get("bank"), "office": p.get("office"),
                "street": comm.get("street"), "city": comm.get("city"), "state": comm.get("state"), "zip": comm.get("zip"),
                "email": comm.get("email"), "phone": comm.get("phone"), "website": comm.get("website"),
                "blocks": json.dumps(p["blocks"]), "checked": json.dumps(p["checked"]), "dates": json.dumps(p["dates"]),
                "supports": json.dumps(p["supports"]), "text": r["text"], "fetched": r.get("fetched"),
            })
            if code:
                for b in p["blocks"]:
                    nm = b.get("person") or (b.get("name") if b["role"] == "officers" else None)
                    if nm and b["role"] in ("treasurer", "custodian", "officers", "candidate"):
                        z = (b.get("home_zip") or b.get("zip") or b.get("business_zip") or "")[:5]
                        k = " ".join(x for x in [b.get("first"), b.get("last")] if x) or nm
                        people.append({"code": code, "role": b["role"], "name": nm, "k": k, "zip5": z, "email": (b.get("email") or "").lower()})
    cols_r = list(rows[0].keys()) if rows else ["code"]
    with open("reg_rows.jsonl", "w") as fh:
        for x in rows: fh.write(json.dumps(x) + "\n")
    with open("reg_people.jsonl", "w") as fh:
        for x in people: fh.write(json.dumps(x) + "\n")
    spec = "{" + ", ".join(f"'{c}': 'VARCHAR'" for c in cols_r) + "}"
    con.execute(f"create or replace table registry as select * from read_json('reg_rows.jsonl', format='newline_delimited', columns={spec})")
    pspec = "{" + ", ".join(f"'{c}': 'VARCHAR'" for c in ["code", "role", "name", "k", "zip5", "email"]) + "}"
    con.execute(f"create or replace table reg_people as select * from read_json('reg_people.jsonl', format='newline_delimited', columns={pspec})" if people else
                "create or replace table reg_people (code varchar, role varchar, name varchar, k varchar, zip5 varchar, email varchar)")
    os.remove("reg_rows.jsonl"); os.remove("reg_people.jsonl")
    con.execute(f"copy (select * from registry order by coalesce(code, guid)) to '{PQ}/registry.parquet' (format parquet, compression zstd, row_group_size 2000)")
    idx = con.execute("""select code, guid, name, type, coalesce(candidate, listed_candidate) cand, treasurer, custodian,
        city, state, effective from registry order by name""").fetchall()
    cols = ["code", "guid", "name", "type", "cand", "treasurer", "custodian", "city", "state", "effective"]
    with open(os.path.join(OUT, "registry_index.json"), "w") as fh:
        json.dump([dict(zip(cols, x)) for x in idx], fh, separators=(",", ":"))
    log("registry", len(rows), "statements,", sum(1 for x in rows if x["code"]), "with a committee code,",
        sum(1 for x in rows if x["treasurer"]), "with a treasurer;", len(people), "people")
    return "registry.parquet"
