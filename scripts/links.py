"""Connections between committees, built from what they report.

Kinds of link (each stored in both directions, a -> b):
  gave / got   money between committees: a donor or payee name that exactly matches a
               committee's registered name (only names used by one committee)
  vendor       both paid the same business (same name and ZIP)
  staff        both paid the same person (same name and ZIP), refunds to donors left out
  email, phone, address
               same filing email, phone, or mailing address on their SBE reports
  authorizer   the same name signed off on spending (name match only)
  officer      the same treasurer, custodian of the books or officer (name and ZIP) on their
               Statements of Organization

Very common payees and contacts (paid by or shared with dozens of committees, like ad
platforms, banks, or the post office) would link almost everything, so pairs are only
built for values shared by a limited number of committees; hubs.json lists the big ones.
"""
import json, os

CAP_PAY = 40       # payees shared by more committees than this are hubs, not pair links
CAP_CONTACT = 150  # filing contacts (compliance firms file for many committees)
CAP_AUTH = 25
MAX_NEIGHBORS = 120

def build_links(con, q, log, PQ, OUT, max_bytes):
    con.execute(r"""
    create or replace table cname as
    select k, any_value(committee_code) code, count(distinct committee_code) n from (
      select distinct key(committee_name) k, committee_code from reports
      where committee_code is not null and key(committee_name) is not null)
    group by k
    """)
    con.execute(r"""
    create or replace table money as
    with recv as (   -- reported by the committee that received it
      select c.code src, x.committee_code dst, sum(x.amount) amt, count(*) n, min(x.year) y0, max(x.year) y1
      from tx x join cname c on c.k = x.name_key and c.n = 1
      where x.sched in ('A','B') and x.latest and x.kind <> 'large' and x.first_name is null
        and c.code <> x.committee_code
      group by all),
    sent as (        -- reported by the committee that paid it
      select x.committee_code src, c.code dst, sum(x.amount) amt, count(*) n, min(x.year) y0, max(x.year) y1
      from tx x join cname c on c.k = x.name_key and c.n = 1
      where x.sched = 'D' and x.latest and x.first_name is null and c.code <> x.committee_code
      group by all)
    select coalesce(r.src, s.src) src, coalesce(r.dst, s.dst) dst,
      greatest(coalesce(r.amt, 0), coalesce(s.amt, 0)) amt,
      greatest(coalesce(r.n, 0), coalesce(s.n, 0)) n,
      least(r.y0, s.y0) y0, greatest(r.y1, s.y1) y1
    from recv r full join sent s on r.src = s.src and r.dst = s.dst
    """)
    log("money links", q("select count(*), round(sum(amt)) from money"))

    con.execute(r"""
    create or replace table pay as
    select committee_code c, name_key || '|' || zip5 pk, any_value(name) name,
      bool_or(coalesce(is_individual, false) or first_name is not null) person,
      sum(amount) amt, count(*) n
    from tx where sched = 'D' and latest and name_key is not null
      and name_key not in (select k from cname where n = 1)
      -- refunds of contributions go back to donors, not to staff or vendors
      and not regexp_matches(lower(coalesce(detail, '')), 'refund|return(ed)? (of )?contrib|contribution return|chargeback|overpay')
    group by 1, 2
    """)
    con.execute("create or replace table pk_stats as select pk, count(*) payers from pay group by 1")
    con.execute(f"""
    create or replace table share_pay as
    select a.c a, b.c b, case when a.person then 'staff' else 'vendor' end kind,
      count(*) shared, sum(1 / ln(1 + s.payers)) score,
      list({{'k': a.pk, 'label': a.name, 'aa': round(a.amt), 'ab': round(b.amt), 'x': s.payers}}
           order by least(a.amt, b.amt) / ln(1 + s.payers) desc)[1:4] items
    from pay a join pay b on a.pk = b.pk and a.c <> b.c join pk_stats s on s.pk = a.pk
    where s.payers between 2 and {CAP_PAY}
    group by all
    """)
    log("shared payee links", q("select kind, count(*) from share_pay group by 1"))

    con.execute(r"""
    create or replace table contact as
    select committee_code c, 'email' t, lower(submitter_email) v, any_value(lower(submitter_email)) label
      from reports where submitter_email like '%_@_%.%' group by all
    union all
    select committee_code, 'phone', p, any_value(submitter_phone)
      from (select committee_code, submitter_phone, right(regexp_replace(submitter_phone, '[^0-9]', '', 'g'), 10) p from reports)
      where length(p) = 10 and length(replace(p, left(p, 1), '')) > 0 group by all
    union all
    select committee_code, 'address', key(concat_ws(' ', address1, left(regexp_replace(zip, '[^0-9]', '', 'g'), 5))),
      any_value(concat_ws(', ', address1, city, state, zip))
      from reports where address1 is not null and zip is not null group by all
    union all
    select committee_code, 'authorizer', key(authorizing_name), any_value(authorizing_name)
      from tx where sched = 'D' and authorizing_name like '% %' group by all
    union all
    select code, 'officer', key(k) || '|' || coalesce(zip5, ''), any_value(name || ' (' || case role when 'officers' then 'officer' when 'custodian' then 'custodian of the books' else role end || ')')
      from reg_people where role in ('treasurer', 'custodian', 'officers') and k like '% %' group by all
    """)
    # Placeholders some states print in place of a withheld address are not a shared contact.
    con.execute(r"delete from contact where regexp_matches(lower(coalesce(label, '') || ' ' || coalesce(v, '')), 'redact|withheld|not disclosed|confidential|^0+$|\b0{5}\b')")
    con.execute("create or replace table contact_stats as select t, v, count(distinct c) cs from contact group by 1, 2")
    con.execute(f"""
    create or replace table share_contact as
    select a.c a, b.c b, a.t kind, count(*) shared,
      sum(case when a.t = 'authorizer' then 1 when a.t = 'officer' then 4 else 3 end / ln(1 + s.cs)) score,
      list({{'k': a.v, 'label': a.label, 'aa': null::double, 'ab': null::double, 'x': s.cs}} order by s.cs)[1:4] items
    from contact a join contact b on a.t = b.t and a.v = b.v and a.c <> b.c
      join contact_stats s on s.t = a.t and s.v = a.v
    where s.cs between 2 and case when a.t = 'authorizer' then {CAP_AUTH} else {CAP_CONTACT} end
    group by all
    """)
    log("shared contact links", q("select kind, count(*) from share_contact group by 1"))

    con.execute(r"""
    create or replace table links as
    select src a, dst b, 'gave' kind, n shared, ln(1 + amt) / 3 score, amt amount, y0, y1, [] :: struct(k varchar, label varchar, aa double, ab double, x bigint)[] items from money
    union all
    select dst, src, 'got', n, ln(1 + amt) / 3, amt, y0, y1, [] :: struct(k varchar, label varchar, aa double, ab double, x bigint)[] from money
    union all
    select a, b, kind, shared, score * case when kind = 'staff' then 1.5 else 1 end, null, null, null, items from share_pay
    union all
    select a, b, kind, shared, score, null, null, null, items from share_contact
    """)
    con.execute(f"""
    create or replace table links as
    with s as (select a, b, sum(score) strength from links group by 1, 2),
    r as (select *, row_number() over (partition by a order by strength desc, b) rk from s)
    select l.*, r.strength, r.rk from links l join r using (a, b) where r.rk <= {MAX_NEIGHBORS}
    """)
    log("links", q("select count(*), count(distinct a) from links"))

    # write sorted by a, split to stay under the hosting file size limit
    path = f"{PQ}/links.parquet"
    con.execute(f"copy (select * from links order by a, rk, kind) to '{path}' (format parquet, compression zstd, row_group_size 20000)")
    files = []
    k = int(os.path.getsize(path) // max_bytes) + 1
    if k == 1:
        files = ["links.parquet"]
    else:
        os.remove(path)
        for i in range(k):
            fn = f"links_{i+1}.parquet"
            con.execute(f"""copy (select * exclude (grp) from (select *, ntile({k}) over (order by a, rk, kind) grp from links)
               where grp = {i+1} order by a, rk, kind) to '{PQ}/{fn}' (format parquet, compression zstd, row_group_size 20000)""")
            files.append(fn)
    ranges = []
    for fn in files:
        lo, hi = q(f"select min(a), max(a) from read_parquet('{PQ}/{fn}')")[0]
        ranges.append({"file": fn, "min": lo, "max": hi, "bytes": os.path.getsize(f"{PQ}/{fn}")})
    log("links files", ranges)

    def rows(sql):
        cur = con.execute(sql)
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]

    hubs = {
      "payees": rows("""select p.pk k, any_value(p.name) name, bool_or(p.person) person, count(*) committees,
          round(sum(p.amt)) amount, list(p.c order by p.amt desc)[1:60] codes
        from pay p group by 1 having count(*) >= 3 order by committees desc, amount desc limit 150"""),
      "contacts": rows("""select c.t kind, c.v k, any_value(c.label) label, count(distinct c.c) committees,
          list(distinct c.c)[1:60] codes
        from contact c group by 1, 2 having count(distinct c.c) >= 3 order by committees desc limit 150"""),
      "money": rows("""select src, dst, round(amt) amount, n, y0, y1 from money order by amt desc limit 100"""),
      "caps": {"payees": CAP_PAY, "contacts": CAP_CONTACT, "authorizer": CAP_AUTH, "neighbors": MAX_NEIGHBORS},
    }
    with open(os.path.join(OUT, "hubs.json"), "w") as fh:
        json.dump(hubs, fh, separators=(",", ":"), default=str)
    return ranges
