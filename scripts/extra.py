"""Other public sources matched against SBE donors: IRS 527 groups, IRS exempt organizations,
state purchasing (eVA) and election results. Each source is optional: if its files are
missing the build skips it.

Matching is by organization name after removing words like Inc, LLC and The, so a
match means "same name", not proven to be the same entity. The site says so.
"""
import glob, json, os

SUBSECTION = {"02": "Title-holding corporation", "03": "501(c)(3) charity", "04": "501(c)(4) social welfare group",
              "05": "501(c)(5) labor or farm group", "06": "501(c)(6) business league or trade group", "07": "501(c)(7) social club",
              "08": "501(c)(8) fraternal society", "09": "501(c)(9) employee benefit group", "10": "501(c)(10) fraternal society",
              "12": "501(c)(12) cooperative", "13": "501(c)(13) cemetery", "19": "501(c)(19) veterans group", "25": "501(c)(25) title-holding company"}


def dump(OUT, name, obj):
    with open(os.path.join(OUT, name), "w") as fh:
        json.dump(obj, fh, separators=(",", ":"), default=str)


def rows(con, sql):
    cur = con.execute(sql)
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def build(con, log, PQ, OUT):
    out = {}
    con.execute(r"""
    create or replace macro okey(s) as nullif(trim(regexp_replace(regexp_replace(' ' || coalesce(key(s), '') || ' ',
      ' (inc|incorporated|llc|l l c|corp|corporation|co|company|ltd|the|pllc|pc|lp|llp|of virginia|va) ', ' ', 'g'),
      ' (inc|incorporated|llc|l l c|corp|corporation|co|company|ltd|the|pllc|pc|lp|llp) ', ' ', 'g')), '');
    """)
    # SBE donors that are organizations, by cleaned name
    con.execute("""create or replace table org_donors as
      select okey(name) k, donor_key, name, total, gifts, recipients from donors
      where is_individual = false and okey(name) is not null and length(okey(name)) >= 4""")
    con.execute("""create or replace table cmte_keys as
      select distinct okey(committee_name) k, committee_code code from reports where okey(committee_name) is not null""")
    log("organization donors", con.execute("select count(*), count(distinct k) from org_donors").fetchone())

    # ---------- IRS 527 groups ----------
    if os.path.exists("irs/pol_orgs.parquet"):
        con.execute("""create or replace table p_orgs as
          select * exclude (rk) from (select *, row_number() over (partition by ein order by submitted desc) rk
            from 'irs/pol_orgs.parquet' where ein is not null) where rk = 1""")
        con.execute("""create or replace table p_match as
          select o.ein, d.donor_key, d.name sbe_name, d.total sbe_total from p_orgs o join org_donors d on okey(o.org_name) = d.k""")
        con.execute("""create or replace table p_to_va as
          select b.ein, c.code, sum(try_cast(b.amount as double)) amount, count(*) n, min(b.date) first_date, max(b.date) last_date
          from 'irs/pol_expenditures.parquet' b join cmte_keys c on okey(b.name) = c.k
          where upper(b.state) = 'VA' group by all""")
        con.execute("create or replace table p_ein as select ein from p_match union select ein from p_to_va")
        log("527 groups matched", con.execute("select count(*) from p_ein").fetchone()[0])
        con.execute(f"""copy (
          select * exclude (rk) from (select *, row_number() over (partition by ein order by total desc) rk from (
            select a.ein, any_value(a.name) name, any_value(a.city) city, any_value(a.state) state, left(any_value(a.zip), 5) zip5,
              any_value(a.employer) employer, any_value(a.occupation) occupation,
              sum(try_cast(a.amount as double)) total, count(*) gifts, min(a.date) first_date, max(a.date) last_date
            from 'irs/pol_contributions.parquet' a where a.ein in (select ein from p_ein)
            group by a.ein, key(a.name), left(a.zip, 5)))
          where rk <= 3000 order by ein, total desc) to '{PQ}/irs_donors.parquet' (format parquet, compression zstd)""")
        con.execute(f"""copy (select ein, name, city, state, try_cast(amount as double) amount, date, purpose
          from 'irs/pol_expenditures.parquet' where ein in (select ein from p_ein) and upper(state) = 'VA'
          order by ein, date desc) to '{PQ}/irs_va_payments.parquet' (format parquet, compression zstd)""")
        groups = rows(con, """
          with dn as (select ein, sum(try_cast(amount as double)) donations, count(*) n from 'irs/pol_contributions.parquet'
                      where ein in (select ein from p_ein) group by 1),
               offi as (select ein, list(distinct name || coalesce(' (' || nullif(title, '') || ')', ''))[1:12] officers
                        from 'irs/pol_officers.parquet' where ein in (select ein from p_ein) group by 1),
               va as (select ein, sum(amount) to_va, list({'c': code, 'a': round(amount)} order by amount desc)[1:40] recips from p_to_va group by 1),
               sb as (select ein, list(distinct donor_key) donor_keys, sum(sbe_total) sbe_total from p_match group by 1)
          select o.ein, o.org_name name, o.city, o.state, o.purpose, o.email, o.established, o.custodian, o.contact,
            round(dn.donations) donations, dn.n donation_count, round(va.to_va) to_va, va.recips, sb.donor_keys, round(sb.sbe_total) sbe_total, offi.officers
          from p_orgs o join p_ein using (ein) left join dn using (ein) left join offi using (ein) left join va using (ein) left join sb using (ein)
          order by coalesce(sb.sbe_total, 0) + coalesce(va.to_va, 0) desc""")
        dump(OUT, "groups.json", groups)
        out["irs_donors"] = "irs_donors.parquet"; out["irs_va_payments"] = "irs_va_payments.parquet"
        log("527 groups", len(groups))

    # ---------- IRS exempt organizations ----------
    if os.path.exists("irs/eo_va.parquet"):
        np = rows(con, """select d.donor_key, d.name, round(d.total) total, d.gifts, d.recipients, e.EIN ein, e.NAME irs_name,
            e.SUBSECTION subsection, e.NTEE_CD ntee, e.CITY city, try_cast(e.INCOME_AMT as double) income, try_cast(e.ASSET_AMT as double) assets
          from org_donors d join 'irs/eo_va.parquet' e on okey(e.NAME) = d.k order by d.total desc nulls last""")
        for r in np:
            r["kind"] = SUBSECTION.get(r["subsection"], f"501(c)({int(r['subsection'])}) group" if (r["subsection"] or "").isdigit() else "tax-exempt group")
        dump(OUT, "nonprofit_donors.json", np)
        log("nonprofit donors", len(np))

    # ---------- state purchasing ----------
    eva = sorted(glob.glob("eva/orders_*.parquet"))
    if eva:
        con.execute(f"""create or replace table vendors as
          select okey(vendor) k, any_value(vendor) vendor, any_value(vendor_city) city, any_value(vendor_state) state,
            round(sum(amount))::double amount, sum(orders)::bigint orders, min(fiscal_year) fy0, max(fiscal_year) fy1
          from read_parquet({json.dumps(eva)}) where okey(vendor) is not null group by 1""")
        con.execute(f"""create or replace table v_agency as
          select okey(vendor) k, entity, round(sum(amount))::double amount from read_parquet({json.dumps(eva)}) group by all""")
        con.execute(f"""create or replace table v_year as
          select okey(vendor) k, fiscal_year fy, round(sum(amount))::double amount from read_parquet({json.dumps(eva)}) group by all""")
        cs = rows(con, """
          select d.donor_key, d.name, round(d.total) political_total, d.gifts, d.recipients,
            v.vendor, v.city, v.state, v.amount contracts_total, v.orders, v.fy0, v.fy1,
            (select list({'e': entity, 'a': amount} order by amount desc)[1:5] from v_agency a where a.k = v.k) agencies,
            (select list({'y': fy, 'a': amount} order by fy) from v_year y where y.k = v.k) by_year
          from org_donors d join vendors v on v.k = d.k where v.amount > 0 order by v.amount desc""")
        dump(OUT, "contractors.json", cs)
        log("state contractors who give", len(cs))

    # ---------- election results ----------
    if not os.path.exists("elections/results.parquet"):
        dump(OUT, "elections_years.json", [])
    else:
        con.execute("""create or replace table cand_keys as
          select code, candidate, latest_cycle, lower(regexp_extract(regexp_replace(key(candidate), '^((mr|mrs|ms|miss|dr|hon|honorable|the|rev|judge|sen|del|delegate|senator) )+', ''), '^(\\S+)')) f,
            lower(regexp_extract(regexp_replace(key(candidate), ' (jr|sr|ii|iii|iv)$', ''), '(\\S+)$')) l
          from committees where candidate is not null""")
        con.execute(f"""copy (
          with r as (
            select contest_id, try_cast(left(election_date, 10) as date) date, election_type, primary_party, office_name office,
              district_name district, candidate_name candidate, candidate_party_name party, try_cast(votes as bigint) votes,
              is_winner = 'true' winner, number_seats seats,
              lower(regexp_extract(key(candidate_name), '^(\\S+)')) f,
              lower(regexp_extract(regexp_replace(key(candidate_name), ' (jr|sr|ii|iii|iv)$', ''), '(\\S+)$')) l
            from 'elections/results.parquet'
            where candidate_name is not null and not regexp_matches(lower(candidate_name), '^(write-?ins?|total|undervotes|overvotes|blank|scattering)')),
          m0 as (select r.contest_id, r.candidate, c.code,
                  abs(coalesce(try_cast(regexp_extract(c.latest_cycle, '(\\d{{4}})') as int), year(r.date)) - year(r.date)) dd
                  from r join cand_keys c on c.l = r.l and c.f = r.f),
          -- A candidate often has several committees (one per office run). Keep the one whose cycle is closest to the
          -- election; only a tie at that distance (most likely two different people) leaves the race unmatched.
          m as (select contest_id, candidate, min(code) code, count(distinct code) n from m0
                  where dd <= 4 and dd = (select min(dd) from m0 x where x.contest_id = m0.contest_id and x.candidate = m0.candidate)
                  group by 1, 2)
          select r.* exclude (f, l), year(r.date) "year", case when m.n = 1 then m.code end code
          from r left join m using (contest_id, candidate) order by date desc, office, district, votes desc)
          to '{PQ}/elections.parquet' (format parquet, compression zstd)""")
        yrs = rows(con, f"""select "year", count(distinct contest_id) contests, count(*) candidates, count(code) matched
          from '{PQ}/elections.parquet' group by 1 order by 1 desc""")
        dump(OUT, "elections_years.json", yrs)
        out["elections"] = "elections.parquet"
        log("statewide 2025 check", rows(con, f"""select candidate, code from '{PQ}/elections.parquet'
          where "year" = 2025 and district = 'Virginia' and election_type = 'General'"""))
        log("election results", sum(y["candidates"] for y in yrs), "candidate rows,", sum(y["matched"] for y in yrs), "matched to committees")
    return out
