"""Build Follow the Money data files from SBE's raw CSVs.

Input:  raw/<folder>/*.csv  (folders 1999..2011 legacy format, YYYY_MM modern format)
Output: site/data/  JSON summaries + Parquet files the browser queries with DuckDB-WASM.

Every row SBE publishes is kept. Each report row carries `latest` (is this the newest
version of that report?) and `kind`; totals use the newest version of regular reports
so amendments and large-contribution reports are not counted twice, while every
original stays searchable.
"""
import duckdb, glob, json, os, re, sys, datetime, shutil

RAW = "norm"
OUT = os.environ.get("FTM_OUT", "site/data")
PQ = os.path.join(OUT, "pq")
MAX_FILE_BYTES = int(os.environ.get("FTM_MAX_MB", "40")) * 1024 * 1024   # Cloudflare Pages takes files up to 25 MiB

os.makedirs(PQ, exist_ok=True)
con = duckdb.connect("build.duckdb")
con.execute("PRAGMA threads=4")
con.execute("SET preserve_insertion_order=false")

def log(*a):
    print(datetime.datetime.now().strftime("%H:%M:%S"), *a, flush=True)

def q(sql, *args):
    return con.execute(sql, *args).fetchall()

# ---------- helpers (SQL) ----------
con.execute(r"""
create or replace macro d(x) as coalesce(
  case when regexp_matches(trim(x), '^\d{5}$') and try_cast(trim(x) as int) between 30000 and 50000
       then cast(date '1899-12-30' + to_days(try_cast(trim(x) as int)) as date) end,
  case when regexp_matches(x, '^\d{4}-\d{2}-\d{2}') then try_cast(left(x, 10) as date) end,
  try_cast(try_strptime(x, '%m/%d/%Y %I:%M:%S %p') as date),
  try_cast(try_strptime(x, '%m/%d/%Y %H:%M:%S') as date),
  try_cast(try_strptime(x, '%m/%d/%Y') as date),
  try_cast(try_strptime(x, '%Y-%m-%d %H:%M:%S.%f') as date),
  try_cast(try_strptime(x, '%Y-%m-%d %H:%M:%S') as date),
  try_cast(x as date));
create or replace macro ts(x) as coalesce(
  case when regexp_matches(x, '^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}') then try_cast(left(x, 19) as timestamp) end,
  try_strptime(x, '%m/%d/%Y %I:%M:%S %p'),
  try_strptime(x, '%m/%d/%Y %H:%M:%S'),
  try_strptime(x, '%Y-%m-%d %H:%M:%S.%f'),
  try_strptime(x, '%Y-%m-%d %H:%M:%S'),
  try_cast(d(x) as timestamp));
create or replace macro n(x) as try_cast(nullif(regexp_replace(trim(x), '[$,]', '', 'g'), '') as double);
create or replace macro b(x) as case when lower(trim(x)) in ('true','1','y','yes') then true
                                     when lower(trim(x)) in ('false','0','n','no') then false end;
create or replace macro t(x) as nullif(trim(regexp_replace(x, '\s+', ' ', 'g')), '');
create or replace macro sane(x) as case when year(x) between 1980 and year(current_date) + 1 then x end;
create or replace macro key(s) as nullif(lower(regexp_replace(coalesce(s,''), '[^A-Za-z0-9]+', ' ', 'g')), ' ');
""")

def show(label, sql):
    try:
        print("DIAG", label, q(sql)[:40], flush=True)
    except Exception as e:
        print("DIAG", label, "error", e, flush=True)
STATE = os.environ.get("FTM_STATE", "va").lower()
HOME = {"va": "VA", "il": "IL", "pa": "PA", "tx": "TX", "wa": "WA", "co": "CO", "ca": "CA", "mn": "MN", "in": "IN", "ne": "NE", "ok": "OK", "hi": "HI", "nm": "NM", "mi": "MI", "nc": "NC", "ga": "GA"}.get(STATE, STATE.upper())
modern = []
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "states", f"{STATE}_norm.py")).read())

# ---------- report versions ----------
# A report's versions share committee + period + filing kind. The newest submission is `latest`.
con.execute(r"""
create or replace table reports as
select *,
  case when lower(coalesce(filing_type,'')) like '%large%' or lower(coalesce(filing_type,'')) like '%24%hour%'
            or lower(coalesce(filing_type,'')) like '%48%hour%' then 'large'
       when lower(coalesce(filing_type,'')) like '%independent%' then 'independent'
       else 'regular' end kind
from reports
""")
con.execute(r"""
create or replace table reports as
select r.*, row_number() over (
    partition by case when era = 'modern' and report_uid is not null then report_uid
      else concat_ws('|', committee_code, start_date, end_date, filing_type, kind) end
    order by coalesce(amendment_count, 0) desc, submitted desc nulls last, report_id desc) = 1 latest
from reports r
""")
log("reports", q("select era, kind, latest, count(*) from reports group by all order by all"))

# ---------- transactions table ----------
con.execute("""
create or replace table tx as
select * from (select * from tx_modern union all by name select * from tx_legacy) x
""")
con.execute(r"""
create or replace table tx as
select x.*,
  case when coalesce(x.is_individual, x.first_name is not null) and x.first_name is not null
       then t(concat_ws(' ', x.prefix, x.first_name, x.middle_name, x.last_name, x.suffix)) else x.last_name end name,
  key(concat_ws(' ', x.last_name, x.first_name)) name_key,
  left(regexp_replace(coalesce(x.zip,''), '[^0-9]', '', 'g'), 5) zip5,
  coalesce(r.latest, true) latest, coalesce(r.kind, 'regular') kind,
  coalesce(year(x.date), year(r.end_date)) AS "year"
from tx x left join (select report_id, latest, kind, end_date from reports) r using (report_id)
""")
log("tx", q("select sched, count(*), sum(amount) from tx group by 1 order by 1"))


try:
    rejects = q("select s.file_path, count(*) from reject_errors e join reject_scans s using (scan_id) group by 1 order by 2 desc")
except Exception as e:
    rejects = []
print("DIAG rejected rows by file", rejects[:50], flush=True)
show("unparsed date samples", "select sched, folder like '%_%' modern, count(*), list(distinct date_raw)[1:8] from tx where date is null group by all")
show("unparsed amount samples", "select sched, count(*), list(distinct amount_raw)[1:8] from tx where amount is null group by all")
show("tx null dates", "select sched, count(*) filter (where date is null), count(*) filter (where amount is null), count(*) filter (where committee_code is null) from tx group by 1")


# ---------- tidy labels (office names and committee types are typed differently across filings) ----------
def office_label(o):
    if STATE != "va":
        return o
    if not o:
        return None
    l = re.sub(r"[^a-z' ]", " ", o.lower()).replace(" '", " ").replace("' ", " ")
    l = re.sub(r"\s+", " ", l).strip()
    if not l or l in ("none", "n a", "na", "n"):
        return None
    abbr = {"hod": "House of Delegates", "sen": "Senate of Virginia", "sov": "Senate of Virginia", "bos": "Board of Supervisors",
            "sb": "School Board", "cc": "City Council", "ca": "Commonwealth's Attorney", "cwa": "Commonwealth's Attorney",
            "gov": "Governor", "ltgov": "Lieutenant Governor", "lg": "Lieutenant Governor", "ag": "Attorney General"}
    if l in abbr:
        return abbr[l]
    if "house of delegates" in l or l in ("delegate", "house", "state delegate"):
        return "House of Delegates"
    if "senate" in l and "united states" not in l and "us senate" not in l and "u s senate" not in l:
        return "Senate of Virginia"
    if "lieutenant governor" in l or "lt governor" in l:
        return "Lieutenant Governor"
    if "attorney general" in l:
        return "Attorney General"
    if l in ("governor", "governor of virginia"):
        return "Governor"
    l = re.sub(r"^member\s+", "", l)
    small = {"of", "the", "and", "at", "for", "s"}
    words = [w if w in small and i else w.capitalize() for i, w in enumerate(l.split())]
    return " ".join(words).replace("Commonwealth's", "Commonwealth's")
offices = [r[0] for r in q("select distinct office from reports where office is not null")]
con.execute("create or replace table office_map (office varchar, office_label varchar)")
if offices:
    con.executemany("insert into office_map values (?, ?)", [(o, office_label(o)) for o in offices])
con.execute("""create or replace table reports as select r.* exclude (office), coalesce(m.office_label, r.office) office, r.office office_as_filed
  from reports r left join office_map m using (office)""")
con.execute("""update reports set committee_type = regexp_replace(committee_type, 'Out Of State', 'Out of State')""")
show("office labels", "select office, count(*) from reports group by 1 order by 2 desc limit 25")

show("large rows repeated on regular reports", """
  select l.sched, count(*) total, count(*) filter (where exists (select 1 from tx r where r.kind='regular' and r.latest
    and r.committee_code=l.committee_code and r.sched=l.sched and r.amount=l.amount and r.date=l.date
    and r.name_key is not distinct from l.name_key)) repeated
  from tx l join reports p using (report_id) where l.kind='large' and l.latest and p.filing_type like 'Large%' group by 1""")
show("large filing types by sched", "select r.filing_type, t.sched, count(*) from tx t join reports r using (report_id) where t.kind='large' group by all order by 3 desc")

# ---------- committees ----------
con.execute(r"""
create or replace table totals as
select r.committee_code, r.election_cycle,
  sum(coalesce(g.contributions_total, g.a_total + coalesce(g.b_total,0) + coalesce(g.unitemized_total,0))) raised,
  sum(g.expenditures) spent, count(*) reports
from reports r join g using (report_id)
where r.latest and r.kind = 'regular'
group by all
""")
con.execute(r"""
create or replace table committees as
with last as (
  select distinct on (committee_code) * from reports where committee_code is not null
  order by committee_code, end_date desc nulls last, submitted desc nulls last),
cash as (
  select distinct on (committee_code) committee_code, coalesce(h.ending_balance, h.ending_balance_h) cash, r.end_date cash_date
  from reports r join h using (report_id) where r.latest and r.kind = 'regular'
  order by committee_code, r.end_date desc nulls last, r.submitted desc nulls last),
agg as (
  select committee_code, min(year(start_date)) first_year, max(year(end_date)) last_year, count(*) reports,
    max(end_date) last_period_end, max(submitted) last_submitted
  from reports group by 1),
tot as (select committee_code, sum(raised) raised, sum(spent) spent,
          list({'cycle': election_cycle, 'raised': raised, 'spent': spent} order by election_cycle) cycles
        from totals group by 1)
select l.committee_code code, l.committee_name name, l.committee_type type, l.candidate_name candidate, l.party,
  l.office, l.district, l.election_cycle latest_cycle, l.is_final terminated, l.era,
  l.city, l.state, l.fec_number,
  a.first_year, a.last_year, a.reports, a.last_period_end, a.last_submitted,
  tot.raised, tot.spent, tot.cycles, cash.cash, cash.cash_date
from last l join agg a using (committee_code) left join tot using (committee_code) left join cash using (committee_code)
""")
log("committees", q("select count(*), count(raised) from committees")[0])

# ---------- write Parquet ----------
def write_split(table, base, order, where="true"):
    """Write rows to pq/<base>_<YYYY>[_k].parquet, split so each file stays under MAX_FILE_BYTES."""
    files = []
    years = [r[0] for r in q(f"select distinct coalesce(year, 0) from {table} where {where} order by 1")]
    for y in years:
        parts = 1
        while True:
            made, too_big = [], False
            for k in range(parts):
                fn = f"{base}_{y}" + (f"_{k+1}" if parts > 1 else "") + ".parquet"
                path = os.path.join(PQ, fn)
                con.execute(f"""copy (select * exclude (grp) from (
                    select *, ntile({parts}) over (order by {order}) grp from {table}
                    where coalesce(year,0)={y} and {where}) where grp = {k+1} order by {order})
                  to '{path}' (format parquet, compression zstd, row_group_size 50000)""")
                made.append(fn)
                too_big |= os.path.getsize(path) > MAX_FILE_BYTES
            if not too_big:
                break
            for fn in made:
                os.remove(os.path.join(PQ, fn))
            parts += 1
        for fn in made:
            path = os.path.join(PQ, fn)
            lo, hi, cnt = q(f"select min(committee_code), max(committee_code), count(*) from read_parquet('{path}')")[0]
            files.append({"file": fn, "year": y, "rows": cnt, "bytes": os.path.getsize(path), "cmin": lo, "cmax": hi})
    return files

for f in glob.glob(os.path.join(PQ, "*.parquet")):
    os.remove(f)

# Transactions, ordered by committee then date so a committee's rows sit together.
con.execute("""create or replace table tx_out as
  select sched, committee_code, report_id, latest, kind, date, year, amount, total_to_date,
    name, first_name, middle_name, last_name, prefix, suffix, is_individual,
    employer, occupation, employment_place, address1, address2, city, state, zip, zip5,
    detail, valuation_basis, authorizing_name, loan_balance, coborrower, record_id, folder, name_key,
    case when date is null then date_raw end date_as_filed, case when amount is null then amount_raw end amount_as_filed
  from tx""")
tx_files = write_split("tx_out", "tx", "committee_code, date, record_id")
log("tx files", len(tx_files), sum(f["bytes"] for f in tx_files) // 1e6, "MB")

con.execute("""create or replace table reports_out as select r.*, g.* exclude (report_id), h.* exclude (report_id)
  from reports r left join g using (report_id) left join h using (report_id)""")
con.execute(f"copy (select * from reports_out order by committee_code, end_date) to '{PQ}/reports.parquet' (format parquet, compression zstd)")
report_files = "reports.parquet"
if os.path.getsize(os.path.join(PQ, "reports.parquet")) > MAX_FILE_BYTES:
    # Too big for one file on the host: split it in committee order so each part stays under the limit.
    os.remove(os.path.join(PQ, "reports.parquet"))
    parts = 2
    while True:
        made = []
        for k in range(parts):
            fn = f"reports_{k+1}.parquet"
            con.execute(f"""copy (select * exclude (grp) from (select *, ntile({parts}) over (order by committee_code, end_date) grp from reports_out)
              where grp = {k+1} order by committee_code, end_date) to '{os.path.join(PQ, fn)}' (format parquet, compression zstd)""")
            made.append(fn)
        if all(os.path.getsize(os.path.join(PQ, f)) <= MAX_FILE_BYTES for f in made):
            break
        for f in made:
            os.remove(os.path.join(PQ, f))
        parts += 1
    report_files = made
    log("reports split into", len(made), "files")

# Donors: one row per contributor (name + ZIP), sorted by name for fast prefix search.
con.execute(r"""
create or replace table donors as
select name_key || '|' || zip5 donor_key, any_value(name order by date desc) name, name_key, zip5,
  any_value(address1 order by date desc) address1, any_value(address2 order by date desc) address2,
  any_value(city order by date desc) city, any_value(state order by date desc) state, any_value(zip order by date desc) zip,
  any_value(employer order by date desc) employer, any_value(occupation order by date desc) occupation,
  bool_or(coalesce(is_individual, true)) is_individual,
  sum(amount) filter (where latest and kind <> 'large') total, count(*) filter (where latest and kind <> 'large') gifts,
  count(distinct committee_code) recipients, min(date) first_date, max(date) last_date,
  list({'d': date, 'a': amount, 'c': committee_code, 'r': report_id, 's': sched, 'l': latest and kind <> 'large'} order by date desc) gifts_list
from tx where sched in ('A', 'B') and name_key is not null
group by name_key, zip5
""")
con.execute(f"""copy (select * from donors order by name_key, zip5) to '{PQ}/donors.parquet'
  (format parquet, compression zstd, row_group_size 20000)""")
donor_size = os.path.getsize(f"{PQ}/donors.parquet")
log("donors", q("select count(*) from donors")[0][0], donor_size // 1e6, "MB")

con.execute(r"""
create or replace table payees as
select name_key || '|' || zip5 payee_key, any_value(name order by date desc) name, name_key, zip5,
  any_value(city order by date desc) city, any_value(state order by date desc) state,
  sum(amount) filter (where latest) total, count(*) filter (where latest) payments, count(distinct committee_code) payers,
  min(date) first_date, max(date) last_date,
  list({'d': date, 'a': amount, 'c': committee_code, 'r': report_id, 'p': detail, 'l': latest} order by date desc) pay_list
from tx where sched = 'D' and name_key is not null
group by name_key, zip5
""")
con.execute(f"""copy (select * from payees order by name_key, zip5) to '{PQ}/payees.parquet'
  (format parquet, compression zstd, row_group_size 20000)""")

# Split donors/payees if too large for comfortable hosting
def split_sorted(fn, prefix):
    path = f"{PQ}/{fn}"
    if os.path.getsize(path) <= MAX_FILE_BYTES:
        return [fn]
    # Number the rows once, then cut by row ranges, so a retry with more parts doesn't re-sort the whole list.
    con.execute(f"create or replace temp table _split as select row_number() over (order by name_key, zip5) _rn, * from read_parquet('{path}')")
    total = q("select count(*) from _split")[0][0]
    k = int(os.path.getsize(path) // MAX_FILE_BYTES) + 1
    while True:
        out, sizes = [], []
        for i in range(k):
            name = f"{prefix}_{i+1}.parquet"
            lo, hi = total * i // k, total * (i + 1) // k
            con.execute(f"""copy (select * exclude (_rn) from _split where _rn > {lo} and _rn <= {hi} order by _rn)
               to '{PQ}/{name}' (format parquet, compression zstd, row_group_size 20000)""")
            out.append(name); sizes.append(os.path.getsize(f"{PQ}/{name}"))
        if max(sizes) <= MAX_FILE_BYTES:
            break
        for o in out:
            os.remove(f"{PQ}/{o}")
        k = int(k * max(sizes) / MAX_FILE_BYTES * 1.05) + 1   # parts compress unevenly: size up from the biggest one
    con.execute("drop table _split")
    os.remove(path)
    return out
donor_files = split_sorted("donors.parquet", "donors")
payee_files = split_sorted("payees.parquet", "payees")
def ranges(files):
    res = []
    for fn in files:
        lo, hi = q(f"select min(name_key), max(name_key) from read_parquet('{PQ}/{fn}')")[0]
        res.append({"file": fn, "min": lo, "max": hi, "bytes": os.path.getsize(f"{PQ}/{fn}")})
    return res

registry_file, link_files, extra_files = None, [], {}
if STATE == "va":
  import registry
  registry_file = registry.build(con, log, PQ, OUT)
elif not q("select count(*) from information_schema.tables where table_name = 'reg_people'")[0][0]:
  # States whose files list treasurers or officers fill reg_people in their *_norm.py; the rest link by money and payees only.
  con.execute("create or replace table reg_people (code varchar, role varchar, name varchar, k varchar, zip5 varchar, email varchar)")
from links import build_links
link_files = build_links(con, q, log, PQ, OUT, MAX_FILE_BYTES)
if STATE == "va":
  import extra
  try:
      extra_files = extra.build(con, log, PQ, OUT)
  except Exception as e:      # other sources must never break the SBE build
      print("DIAG extra sources failed:", repr(e), flush=True)
      extra_files = {}

# ---------- JSON summaries ----------
def dump(name, obj):
    with open(os.path.join(OUT, name), "w") as fh:
        json.dump(obj, fh, separators=(",", ":"), default=str)

def rows(sql):
    cur = con.execute(sql)
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]

dump("committees.json", rows("""select code, name, type, candidate, party, office, district, latest_cycle, terminated, era,
  first_year, last_year, reports, last_period_end, round(raised) raised, round(spent) spent, round(cash) cash, cash_date,
  [ {'c': x.cycle, 'r': round(x.raised), 's': round(x.spent)} for x in coalesce(cycles, []) ] cycles
  from committees order by coalesce(raised, 0) desc"""))

dump("trends.json", {
  "by_year": rows("""select year(r.end_date) AS "year", round(sum(raised)) raised, round(sum(spent)) spent from
     (select r.report_id, r.end_date, coalesce(g.contributions_total, 0) raised, coalesce(g.expenditures, 0) spent
      from reports r join g using (report_id) where r.latest and r.kind='regular') r
     where year(r.end_date) between 1995 and year(current_date) group by 1 order by 1"""),
  "by_type": rows("""select year(r.end_date) AS "year", coalesce(c.type, 'Unknown') type, round(sum(coalesce(g.contributions_total,0))) raised
     from reports r join g using (report_id) left join committees c on c.code = r.committee_code
     where r.latest and r.kind='regular' and year(r.end_date) between 1995 and year(current_date) group by all order by 1, 3 desc"""),
  "by_month": rows("""select strftime(date_trunc('month', date), '%Y-%m') AS "month", round(sum(amount)) amount, count(*) n
     from tx where sched='A' and latest and kind<>'large' and date >= date '2012-01-01' and date <= current_date group by 1 order by 1"""),
  "in_state": rows(f"""select year, round(sum(amount) filter (where upper(state)='{HOME}')) va,
     round(sum(amount) filter (where upper(coalesce(state,''))<>'{HOME}')) other from tx
     where sched='A' and latest and kind<>'large' and year between 1995 and year(current_date) group by 1 order by 1"""),
  "size": rows("""select year, case when amount < 250 then 'Under $250' when amount < 1000 then '$250 to $999'
       when amount < 10000 then '$1,000 to $9,999' when amount < 100000 then '$10,000 to $99,999' else '$100,000 and up' end bucket,
       round(sum(amount)) amount, count(*) n from tx
     where sched='A' and latest and kind<>'large' and year between 1995 and year(current_date) group by all order by 1"""),
})

years = [r[0] for r in q("select distinct year from tx where year between 1995 and year(current_date) order by 1 desc")]
top = {}
for y in years:
    top[str(y)] = {
      "recipients": rows(f"""select committee_code c, round(sum(amount)) a, count(*) n from tx
         where sched in ('A','B') and latest and kind<>'large' and year={y} group by 1 order by 2 desc limit 50"""),
      "donors": rows(f"""select name_key || '|' || zip5 k, any_value(name) name, any_value(city) city, any_value(state) state,
         round(sum(amount)) a, count(*) n, count(distinct committee_code) rc from tx
         where sched in ('A','B') and latest and kind<>'large' and year={y} and name_key is not null group by name_key, zip5 order by a desc limit 50"""),
      "payees": rows(f"""select name_key || '|' || zip5 k, any_value(name) name, any_value(city) city, any_value(state) state,
         round(sum(amount)) a, count(*) n, count(distinct committee_code) pc from tx
         where sched='D' and latest and year={y} and name_key is not null group by name_key, zip5 order by a desc limit 50"""),
      "employers": rows(f"""select upper(employer) e, round(sum(amount)) a, count(*) n, count(distinct name_key||zip5) people from tx
         where sched='A' and latest and kind<>'large' and year={y} and coalesce(is_individual, true)
           and employer is not null and upper(employer) not in ('SELF','SELF-EMPLOYED','SELF EMPLOYED','RETIRED','NONE','N/A','NA','NOT EMPLOYED','HOMEMAKER','INFORMATION REQUESTED')
         group by 1 order by 2 desc limit 50"""),
    }
dump("top.json", top)

dump("latest.json", rows("""select report_id, committee_code, committee_name, filing_type, kind, is_amendment, start_date, end_date, submitted,
   round(g.contributions_total) raised, round(g.expenditures) spent
   from reports r left join g using (report_id) where era='modern' order by submitted desc nulls last limit 200"""))

meta = {
  "built": datetime.datetime.utcnow().replace(microsecond=0).isoformat() + "Z",
  "state": STATE,
  "sbe_latest_folder": modern[-1] if modern else None,
  "counts": dict(q("select sched, count(*) from tx group by 1")),
  "reports": q("select count(*) from reports")[0][0],
  "committees": q("select count(*) from committees")[0][0],
  "donors": q("select count(*) from donors")[0][0],
  "latest_submitted": q("select max(submitted) from reports")[0][0],
  "unreadable_rows": sum(r[1] for r in rejects),
  "years": years,
  "files": {"tx": tx_files, "reports": report_files, "donors": ranges(donor_files), "payees": ranges(payee_files), "links": link_files, "registry": registry_file, **extra_files},
}
dump("meta.json", meta)
total = sum(os.path.getsize(p) for p in glob.glob(f"{OUT}/**/*", recursive=True) if os.path.isfile(p))
log("site data bytes", total)
meta_ns = json.load(open("normalize-stats.json")) if os.path.exists("normalize-stats.json") else {}
print("NORMALIZE", {k: v for k, v in meta_ns.items() if k != "detail"})
print(json.dumps({k: v for k, v in meta.items() if k != "files"}, default=str, indent=1))

# ---------- sanity summary for the build log ----------
show("top committees", "select code, name, type, round(raised), round(spent), round(cash), last_year from committees order by raised desc nulls last limit 15")
show("by year", "select year(r.end_date) y, round(sum(g.contributions_total)/1e6,1) raised_m, count(*) from reports r join g using (report_id) where r.latest and r.kind='regular' group by 1 order by 1")
show("tx per year file", "select year, count(*) from tx group by 1 order by 1")
show("committees without totals", "select type, count(*) from committees where raised is null group by 1")
show("cycles for candidates", "select latest_cycle, count(*) from committees where candidate is not null group by 1 order by 2 desc limit 15")
