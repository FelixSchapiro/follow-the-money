"""Shared reader for states on the TRACER system that publish yearly ContributionLoanExtract and ExpenditureExtract files
(Oklahoma, Nebraska). Set ST (folder code), STNAME, ABBR and R/E (column names) before exec()-ing this file.

The extracts list transactions, each with the committee (Org ID) and the day it was filed, but no report id. Each
committee's items filed on one day are grouped into one report. A record marked Amended was replaced by a later
version; those go into a matching superseded group, so totals use only the current version.
"""
def tp(kind):
    return f"read_parquet('states/{ST}/*_{kind}.parquet', union_by_name=true)"
def c(x):
    return 'null' if x is None else '"' + x + '"'
con.execute(r"""create or replace macro tdate(x) as sane(coalesce(try_cast(left(trim(x), 10) as date),
  try_cast(try_strptime(trim(x), '%m/%d/%Y %I:%M:%S %p') as date), try_cast(try_strptime(trim(x), '%m/%d/%Y') as date)))""")
con.execute(rf"""
create or replace table tr_tx as
select case when {c(R['type'])} ilike '%kind%' then 'B' when {c(R['type'])} ilike '%forgiv%' then 'C' when {c(R['type'])} ilike '%loan%' then 'E'
            when {c(R['type'])} ilike '%interest%' or {c(R['type'])} ilike '%refund%' or {c(R['type'])} ilike '%other%' then 'C' else 'A' end sched,
  t({c(R['org'])}) code, t({c(R['cname'])}) cname, t({c(R['ctype'])}) ctype, t({c(R['cand'])}) cand, {c(R['ptype'])} ptype,
  {c(R['last'])} l, "First Name" f, "Middle Name" m, "Suffix" s, "Address 1" a1, "Address 2" a2, "City" city, "State" st, "Zip" zip,
  "Employer" employer, "Occupation" occupation, {c(R['date'])} dt, {c(R['amt'])} amt, "Filed Date" filed, "Amended" amended,
  t(concat_ws(' — ', t({c(R['type'])}), t({c(R.get('type2'))}), t("Description"))) detail, {c(R['id'])} rid
from {tp('contributionloanextract')} where coalesce({c(R['type'])}, '') not in ('Pledge')   -- a pledge is a promise, not money
union all by name
select 'D' sched,
  t({c(E['org'])}) code, t({c(E['cname'])}) cname, t({c(E['ctype'])}) ctype, t({c(E['cand'])}) cand, {c(E['ptype'])} ptype,
  {c(E['last'])} l, "First Name" f, "Middle Name" m, "Suffix" s, "Address 1" a1, "Address 2" a2, "City" city, "State" st, "Zip" zip,
  "Employer" employer, "Occupation" occupation, {c(E['date'])} dt, {c(E['amt'])} amt, "Filed Date" filed, "Amended" amended,
  t(concat_ws(' — ', t({c(E['type'])}), t({c(E.get('type2'))}), t({c(E.get('purpose'))}), t("Description"),
     t({c(E.get('so'))}) || ' ' || t({c(E.get('target'))}))) detail, {c(E['id'])} rid
from {tp('expenditureextract')}
-- An in-kind gift received is also entered as an offsetting expenditure; the receipt side already counts it.
where coalesce({c(E['type'])}, '') not in ('In-Kind', 'In-Kind Contribution (Exp)')
""")
con.execute("""create or replace table tr_tx as select *, (coalesce(amended, '') ilike 'y%' or trim(coalesce(amended, '')) in ('1', 'true', 'True')) superseded,
  tdate(filed) fday from tr_tx where code is not null""")
con.execute(rf"""
create or replace table reports as
select hash(code || '|' || coalesce(cast(fday as varchar), '') || '|' || superseded) % 9000000000000000 report_id,
  code || '|' || coalesce(cast(fday as varchar), '') report_uid, 'modern' era, null::varchar folder,
  code committee_code, any_value(cname) committee_name, any_value(ctype) committee_type, any_value(cand) candidate_name,
  null::varchar party, null::varchar office, null::varchar district,
  null::boolean is_statewide, null::boolean is_general_assembly, null::boolean is_local, null::varchar fec_number,
  year(fday) report_year, case when superseded then 'Items filed this day (replaced by amendments)' else 'Items filed this day' end filing_type,
  superseded is_amendment, case when superseded then -1 else 0 end amendment_count, false is_final, null::boolean no_activity,
  min(tdate(dt)) start_date, max(tdate(dt)) end_date, null::date due_date, fday filing_date,
  try_cast(fday as timestamp) submitted, cast(year(fday) as varchar) election_cycle,
  null::date cycle_start, null::date cycle_end, null::date referendum_date, null::double balance_last_period,
  null::varchar address1, null::varchar address2, null::varchar address3, null::varchar city, '{ABBR}' state, null::varchar zip,
  null::varchar submitter_phone, null::varchar submitter_email, null::varchar account_id, null::boolean is_xml_upload
from tr_tx group by code, fday, superseded
""")
log(f"{STNAME} filing days", q("select count(*), count(distinct committee_code), count(*) filter (where amendment_count < 0) from reports")[0])
show("committee types", "select committee_type, count(*), count(distinct committee_code) from reports group by 1 order by 2 desc limit 15")
show("receipt types", f"select {c(R['type'])}, count(*) from {tp('contributionloanextract')} group by 1 order by 2 desc limit 15")
show("expenditure types", f"select {c(E['type'])}, count(*) from {tp('expenditureextract')} group by 1 order by 2 desc limit 15")
show("amended values", "select amended, count(*) from tr_tx group by 1 order by 2 desc limit 6")
con.execute(r"""
create or replace table tx_modern as
select sched, t(f) first_name, t(m) middle_name, t(l) last_name, null::varchar prefix, t(s) suffix,
  case when ptype ilike 'individual%' then true when t(ptype) is not null then false end is_individual,
  t(a1) address1, t(a2) address2, t(city) city, t(st) state, t(zip) zip, t(employer) employer, t(occupation) occupation,
  null::varchar employment_place, tdate(dt) date, n(amt) amount, null::double total_to_date, detail,
  null::varchar valuation_basis, null::varchar authorizing_name, null::double loan_balance, null::varchar coborrower,
  t(rid) record_id, dt date_raw, amt amount_raw, hash(code || '|' || coalesce(cast(fday as varchar), '') || '|' || superseded) % 9000000000000000 report_id,
  null::varchar folder, code committee_code
from tr_tx""")
con.execute("create or replace table tx_legacy as select * from tx_modern limit 0")
log(f"{STNAME} transactions", q("select sched, count(*), round(sum(amount)) from tx_modern group by 1 order by 1"))
con.execute("""create or replace table g as
select r.report_id, null::double a_count, s.a a_total, null::double b_count, s.b b_total, null::double unitemized_count,
  null::double unitemized_total, null::double unitemized_inkind_total, null::double contributions_count,
  coalesce(s.a, 0) + coalesce(s.b, 0) contributions_total, s.c other_receipts, s.dd expenditures, null::double inkind_and_expenditures,
  s.e loans_received, null::double loans_paid, null::double loan_balance
from reports r left join (select report_id, sum(amount) filter (where sched='A') a, sum(amount) filter (where sched='B') b,
  sum(amount) filter (where sched='C') c, sum(amount) filter (where sched='D') dd, sum(amount) filter (where sched='E') e from tx_modern group by 1) s using (report_id)""")
con.execute("""create or replace table h as select report_id, null::double beginning_balance, null::double h_contributions,
  null::double expendable_funds, null::double payments_made, null::double ending_balance_h, null::double unpaid_debts,
  null::double cycle_receipts, null::double cycle_disbursements, null::double ending_balance from reports""")
