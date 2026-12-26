"""For BillWonk (billwonk.com): top donors for each current Virginia legislator, from Felix's Follow the Money data (Virginia Department of Elections reports).

Reads the published files at felixschapiro.com/follow-the-money: committees.json to find each member's campaign
committee, and the yearly transaction files for the recent years. Writes public/data/donors.json.
Names and cities only; no street addresses.
"""
import json, os, re, sys, tempfile, urllib.request
from datetime import datetime, timezone

import duckdb

ROOT = os.environ.get("OUT", "out")  # where donors.json and money.json are written
LEGISLATORS = "https://billwonk.com/data/legislators.json"
FTM = "https://felixschapiro.com/follow-the-money/"
UA = {"User-Agent": "Mozilla/5.0 (compatible; personal bill tracker)"}
FIRST_YEAR = 2023
TOP = 10


def get(url, binary=False):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300) as r:
        data = r.read()
    return data if binary else data.decode("utf-8")


def words(name):
    n = re.sub(r"\(.*?\)|\".*?\"", " ", (name or "").lower())
    if "," in n:
        a, b = n.split(",", 1)
        if not re.fullmatch(r"\s*(jr|sr|ii|iii|iv)\.?\s*", b.split(",")[0]):
            n = f"{b} {a}"
    n = re.sub(r"\b(mr|mrs|ms|dr|the honorable|hon|jr|sr|ii|iii|iv)\b\.?", " ", n)
    return re.findall(r"[a-z]+", n)


def key(name):
    parts = words(name)
    return f"{parts[-1]}|{parts[0][0]}" if parts else ""


def last(name):
    parts = words(name)
    return parts[-1] if parts else ""


def district_of(text):
    m = re.search(r"(\d+)", text or "")
    return str(int(m.group(1))) if m else ""


def main():
    os.makedirs(ROOT, exist_ok=True)
    leg = json.loads(get(LEGISLATORS))
    meta = json.loads(get(FTM + "data/meta.json"))
    committees = json.loads(get(FTM + "data/committees.json"))
    def chamber(c):
        o = (c.get("office") or "").strip().lower()
        if re.search(r"\bu\.\s?s\b|\bus (senate|house)|united states|congress", o):
            return "X"
        if re.search(r"senat", o) or o == "sd":
            return "S"
        if re.search(r"delegate|state house", o) or o in ("hd", "house"):
            return "H"
        return "" if o in ("", "0.00", "none", "n/a", "na") else "X"  # "" = office left blank; "X" = some other office
    active = lambda c: (c.get("last_year") or 0) >= FIRST_YEAR
    by_key, by_last = {}, {}
    for c in committees:
        if "candidate" not in (c.get("type") or "").lower() or not c.get("candidate"):
            continue
        ch = chamber(c)
        if ch == "X":
            continue
        by_key.setdefault(key(c["candidate"]), []).append((ch, c))
        by_last.setdefault(last(c["candidate"]), []).append((ch, c))
    matches = {}
    for m in leg["members"]:
        dist = str(m.get("district"))
        here = lambda c: district_of(c.get("district")) == dist
        named = by_key.get(key(m["name"]), [])
        tries = [
            [c for ch, c in named if ch == m["chamber"] and active(c) and here(c)],
            [c for ch, c in named if ch == m["chamber"] and active(c)],
            [c for ch, c in named if ch == "" and active(c)],                 # office left blank on the filing
            [c for ch, c in by_last.get(last(m["name"]), []) if ch in (m["chamber"], "") and active(c) and here(c)],  # nicknames
            [c for ch, c in by_last.get(last(m["name"]), []) if ch in (m["chamber"], "") and active(c)
             and words(m["name"])[0] in words(c["candidate"])],                # goes by a middle name ("Charles Andrew Rice")
            [c for ch, c in named if ch == m["chamber"] and here(c)],          # only an older committee, same seat
        ]
        same = next((t for t in tries if t), [])
        if not same:
            near = [c for c in committees if last(m["name"]) and last(m["name"]) in words(c.get("candidate") or c.get("name"))][:6]
            print("donors: no committee for", m["id"], m["name"], m["chamber"], m.get("district"), "| near:",
                  [(c.get("code"), c.get("candidate"), c.get("office"), c.get("district"), c.get("last_year"), c.get("type")) for c in near], flush=True)
            continue
        best = sorted(same, key=lambda c: ((c.get("last_year") or 0) < FIRST_YEAR, bool(c.get("terminated")), -(c.get("last_year") or 0), -(c.get("raised") or 0)))[0]
        if (best.get("last_year") or 0) < FIRST_YEAR:
            print("donors: only an old committee for", m["id"], m["name"], [(c.get("code"), c.get("candidate"), c.get("office"), c.get("district"), c.get("last_year")) for c in same][:4], flush=True)
        matches[m["id"]] = best
    codes = sorted({c["code"] for c in matches.values()})
    print(f"donors: {len(matches)} of {len(leg['members'])} members matched to a campaign committee", flush=True)

    files = [f for f in meta["files"]["tx"] if (f.get("year") or 0) >= FIRST_YEAR
             and any(f["cmin"] <= c <= f["cmax"] for c in codes)]
    tmp = tempfile.mkdtemp()
    paths = []
    for f in files:
        path = os.path.join(tmp, f["file"])
        with open(path, "wb") as fh:
            fh.write(get(FTM + "data/pq/" + f["file"], binary=True))
        paths.append(path)
    print(f"donors: read {len(paths)} transaction files from {FIRST_YEAR} on", flush=True)
    con = duckdb.connect()
    con.execute("create table want (code varchar)")
    con.executemany("insert into want values (?)", [(c,) for c in codes])
    rows = con.execute(f"""
      with g as (
        select committee_code code, name_key, zip5, any_value(name order by date desc) name, any_value(city order by date desc) city,
          any_value(state order by date desc) state, bool_or(coalesce(is_individual, true)) person, sum(amount) total, count(*) gifts
        from read_parquet({json.dumps(paths)}, union_by_name = true)
        where committee_code in (select code from want) and sched in ('A', 'B') and latest and kind <> 'large'
          and year >= {FIRST_YEAR} and amount > 0
        group by all),
      r as (select *, row_number() over (partition by code order by total desc) rk, sum(total) over (partition by code) itemized from g)
      select code, name, city, state, person, round(total), gifts, round(itemized) from r where rk <= {TOP} order by code, rk""").fetchall() if paths else []
    if paths:
        write_money(con, paths, matches, meta)
    by_code = {}
    for code, name, city, state, person, total, gifts, itemized in rows:
        e = by_code.setdefault(code, {"itemized": itemized, "donors": []})
        e["donors"].append([name, ", ".join(x for x in (city, state) if x), int(total), gifts, bool(person)])
    out = {}
    for mid, c in matches.items():
        e = by_code.get(c["code"], {"itemized": 0, "donors": []})
        out[mid] = {"code": c["code"], "committee": c["name"], "raisedAllTime": c.get("raised"), "itemized": e["itemized"], "donors": e["donors"]}
    data = {"source": FTM, "since": FIRST_YEAR, "built": meta.get("built"), "members": out}
    path = os.path.join(ROOT, "donors.json")
    old = json.load(open(path)) if os.path.exists(path) else {}
    if {k: v for k, v in old.items() if k != "generated"} != data:
        data["generated"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
        json.dump(data, open(path, "w"), separators=(",", ":"), ensure_ascii=False)
    print(f"donors: wrote top donors for {sum(1 for v in out.values() if v['donors'])} members", flush=True)


MONEY_MAX_BYTES = 2_400_000


def write_money(con, paths, matches, meta):
    """Every donor's total to each current member, so a bill page can add them up for its patrons, committee and chamber.

    public/data/money.json: donors [[name, "City, ST", person, employer?]], members {id: {code, committee, itemized, gifts, g: [donor, amount, ...]}}.
    Pairs under `min` dollars are left out only if the file would be too big; each member's itemized total still counts them.
    """
    try:
        code_of = {c["code"]: mid for mid, c in matches.items()}
        pairs = con.execute(f"""
          select committee_code code, name_key || '|' || coalesce(zip5, '') dk,
            any_value(name order by date desc) name, any_value(city order by date desc) city, any_value(state order by date desc) state,
            bool_or(coalesce(is_individual, true)) person, round(sum(amount)) total, count(*) gifts,
            any_value(employer order by date desc) employer
          from read_parquet({json.dumps(paths)}, union_by_name = true)
          where committee_code in (select code from want) and sched in ('A', 'B') and latest and kind <> 'large'
            and year >= {FIRST_YEAR} and amount > 0 and name_key is not null
          group by all""").fetchall()
        sums = {}
        for code, dk, name, city, state, person, total, gifts, employer in pairs:
            s = sums.setdefault(code, [0, 0]); s[0] += total or 0; s[1] += gifts
        for floor in (0, 100, 200, 250, 500, 1000, 2500):
            keep = [p for p in pairs if (p[6] or 0) > floor]
            idx, donors, members = {}, [], {}
            for code, dk, name, city, state, person, total, gifts, employer in sorted(keep, key=lambda p: -(p[6] or 0)):
                if dk not in idx:
                    idx[dk] = len(donors)
                    emp = (employer or "").strip() if person else ""
                    if re.fullmatch(r"(?i)(self|self[- ]employed|retired|none|n/?a|not employed|homemaker|information requested.*|unemployed|requested)", emp):
                        emp = ""
                    donors.append([name, ", ".join(x for x in (city, state) if x), 1 if person else 0] + ([emp[:60]] if emp else []))
                mid = code_of[code]
                m = members.setdefault(mid, {"code": code, "committee": matches[mid]["name"], "itemized": round(sums[code][0]), "gifts": sums[code][1], "g": []})
                m["g"] += [idx[dk], int(total)]
            data = {"source": FTM, "since": FIRST_YEAR, "built": meta.get("built"), "min": floor, "donors": donors, "members": members}
            text = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
            if len(text.encode()) <= MONEY_MAX_BYTES:
                break
        path = os.path.join(ROOT, "money.json")
        old = json.load(open(path)) if os.path.exists(path) else {}
        if {k: v for k, v in old.items() if k != "generated"} != data:
            data["generated"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
            text = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
            open(path, "w").write(text)
        print(f"money: {len(donors)} donors, {sum(len(m['g']) // 2 for m in members.values())} donor-member pairs over ${floor}, "
              f"{len(text.encode()) // 1024} KB", flush=True)
    except Exception as e:  # extra; never fail the job over it
        print("money: skipped:", e, file=sys.stderr, flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # donors are extra; never fail the legislator job over them
        print("donors: skipped:", e, file=sys.stderr)
