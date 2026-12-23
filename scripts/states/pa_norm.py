"""Pennsylvania: read the Department of State's yearly full exports (states/pa/<kind>_<year>.parquet,
made by pa_pull.py) into the shared tables reports, g, h, tx_modern and tx_legacy. Run by build.py with exec().

  reports <- filer files (one row per filed report; FILERID is the committee or candidate)
  g, h    <- totals on the filer row (monetary and in-kind contributions, beginning balance) plus itemized spending
  tx A    <- contributions, Schedule I parts       tx B <- contributions, Schedule II (in-kind) parts
  tx C    <- other receipts                        tx D <- expenditures
  tx F    <- debts
A contribution row can carry up to three dated amounts; each becomes its own transaction.
"""
PA = "states/pa"
def pap(kind):
    return f"read_parquet('{PA}/{kind}_*.parquet', union_by_name=true)"
con.execute(r"create or replace macro ymd(x) as sane(coalesce(try_cast(try_strptime(trim(x), '%Y%m%d') as date), d(x)))")
CYCLE = {"1": "6th Tuesday before the primary", "2": "2nd Friday before the primary", "3": "30 days after the primary",
         "4": "6th Tuesday before the general", "5": "2nd Friday before the general", "6": "30 days after the general",
         "7": "Annual report", "8": "24-hour report", "9": "Other report"}
FTYPE = {"1": "Candidate", "2": "Political committee", "3": "Other filer"}
case_cycle = "case CYCLE " + " ".join(f"when '{k}' then '{v}'" for k, v in CYCLE.items()) + " else concat('Cycle ', CYCLE) end"
case_type = "case FILERTYPE " + " ".join(f"when '{k}' then '{v}'" for k, v in FTYPE.items()) + " else FILERTYPE end"
OFFICES = {"GOV": "Governor", "LTG": "Lieutenant Governor", "ATG": "Attorney General", "AUD": "Auditor General", "TRE": "State Treasurer",
           "STS": "State Senate", "STH": "State House", "SPM": "Supreme Court", "SPR": "Superior Court", "CCJ": "Commonwealth Court",
           "USS": "U.S. Senate", "USC": "U.S. House", "CPJ": "Court of Common Pleas", "MCJ": "Magisterial District Judge"}
con.execute("create or replace table pa_office (code varchar, label varchar)")
con.executemany("insert into pa_office values (?, ?)", list(OFFICES.items()))
con.execute(rf"""
create or replace table reports as
select * from (
select coalesce(try_cast(CampaignfinanceID as bigint), hash(concat_ws('|', FILERID, EYEAR, CYCLE)) % 9000000000000000) report_id, concat_ws('|', FILERID, EYEAR, CYCLE) report_uid, 'modern' era, null::varchar folder,
  t(FILERID) committee_code, t(FILERNAME) committee_name, {case_type} committee_type,
  case when FILERTYPE = '1' then t(FILERNAME) end candidate_name, t(PARTY) party, coalesce(m.label, t(OFFICE)) office, case when try_cast(DISTRICT as int) > 0 then t(DISTRICT) end district,
  null::boolean is_statewide, null::boolean is_general_assembly, null::boolean is_local, null::varchar fec_number,
  try_cast(EYEAR as int) report_year, {case_cycle} filing_type, b(AMMEND) is_amendment, null::int amendment_count,
  coalesce(b(TERMINATE), false) is_final, null::boolean no_activity,
  null::date start_date, case when CYCLE = '7' then make_date(try_cast(EYEAR as int), 12, 31) end end_date, null::date due_date,
  sane(d(SubmittedDate)) filing_date, try_cast(sane(d(SubmittedDate)) as timestamp) submitted, t(EYEAR) election_cycle,
  null::date cycle_start, null::date cycle_end, null::date referendum_date, n(BEGINNING) balance_last_period,
  t(ADDRESS1) address1, t(ADDRESS2) address2, null::varchar address3, t(CITY) city, t(STATE) state, t(ZIPCODE) zip,
  t(PHONE) submitter_phone, null::varchar submitter_email, null::varchar account_id, null::boolean is_xml_upload,
  n(MONETARY) monetary, n(INKIND) inkind
from {pap('filer')} left join pa_office m on m.code = upper(trim(OFFICE)) where t(FILERID) is not null)
qualify row_number() over (partition by report_id order by submitted desc nulls last) = 1
""")
# Reports have no period dates; give each one an end date from its filing date so pages can order them.
con.execute("update reports set end_date = coalesce(end_date, filing_date)")
log("Pennsylvania reports", q("select count(*), count(distinct committee_code) from reports")[0])
show("filing types", "select filing_type, is_amendment, count(*) from reports group by all order by 3 desc")

PERSON = "null::varchar first_name, null::varchar middle_name, t({n}) last_name, null::varchar prefix, null::varchar suffix"
con.execute(rf"""
create or replace table tx_modern as
with c as (
  select *, unnest([{{'d': CONTDATE1, 'a': CONTAMT1, 'i': 1}}, {{'d': CONTDATE2, 'a': CONTAMT2, 'i': 2}}, {{'d': CONTDATE3, 'a': CONTAMT3, 'i': 3}}]) x
  from {pap('contrib')} where regexp_matches(coalesce(trim(Section), ''), '^(I{{1,2}}[A-Z]?)?$'))
select case when Section like 'II%' then 'B' else 'A' end sched, {PERSON.format(n='CONTRIBUTOR')},
  case when Section = 'IA' then false end is_individual,
  t(ADDRESS1) address1, t(ADDRESS2) address2, t(CITY) city, t(STATE) state, t(ZIPCODE) zip,
  t(ENAME) employer, t(OCCUPATION) occupation, t(concat_ws(', ', t(ECITY), t(ESTATE))) employment_place,
  ymd(x.d) date, n(x.a) amount, null::double total_to_date, t(CONTDESC) detail,
  null::varchar valuation_basis, null::varchar authorizing_name, null::double loan_balance, null::varchar coborrower,
  concat(coalesce(CampaignFinanceID, concat_ws('|', FilerID, EYEAR, CYCLE)), '-', x.i) record_id, x.d date_raw, x.a amount_raw,
  coalesce(try_cast(CampaignFinanceID as bigint), hash(concat_ws('|', FilerID, EYEAR, CYCLE)) % 9000000000000000) report_id, null::varchar folder, t(FilerID) committee_code
from c where x.i = 1 or coalesce(n(x.a), 0) <> 0
union all
select 'C' sched, {PERSON.format(n='RECNAME')}, null is_individual, t(ADDRESS1), t(ADDRESS2), t(CITY), t(STATE), t(ZIPCODE),
  null, null, null, ymd(RECDATE), n(RECAMT), null, t(RECDESC), null, null, null, null, null, RECDATE, RECAMT,
  coalesce(try_cast(CampaignFinanceID as bigint), hash(concat_ws('|', FILERID, EYEAR, CYCLE)) % 9000000000000000), null, t(FILERID)
from {pap('receipt')}
union all
select 'D' sched, {PERSON.format(n='EXPNAME')}, null, t(ADDRESS1), t(ADDRESS2), t(CITY), t(STATE), t(ZIPCODE),
  null, null, null, ymd(EXPDATE), n(EXPAMT), null, t(EXPDESC), null, null, null, null, null, EXPDATE, EXPAMT,
  coalesce(try_cast(CampaignFinanceID as bigint), hash(concat_ws('|', FILERID, EYEAR, CYCLE)) % 9000000000000000), null, t(FILERID)
from {pap('expense')}
union all
select 'F' sched, {PERSON.format(n='DBTNAME')}, null, t(ADDRESS1), t(ADDRESS2), t(CITY), t(STATE), t(ZIPCODE),
  null, null, null, ymd(DBTDATE), n(DBTAMT), null, t(DBTDESC), null, null, null, null, null, DBTDATE, DBTAMT,
  coalesce(try_cast(CampaignFinanceID as bigint), hash(concat_ws('|', FILERID, EYEAR, CYCLE)) % 9000000000000000), null, t(FILERID)
from {pap('debt')}
""")
con.execute("create or replace table tx_legacy as select * from tx_modern limit 0")
log("Pennsylvania transactions", q("select sched, count(*), round(sum(amount)) from tx_modern group by 1 order by 1"))

con.execute("""create or replace table g as
select r.report_id, null::double a_count, s.a_total, null::double b_count, s.b_total,
  null::double unitemized_count, null::double unitemized_total, null::double unitemized_inkind_total, null::double contributions_count,
  coalesce(s.a_total, 0) + coalesce(s.b_total, 0) contributions_total, s.c_total other_receipts, s.d_total expenditures,
  null::double inkind_and_expenditures, null::double loans_received, null::double loans_paid, s.f_total loan_balance
from reports r left join (select report_id, sum(amount) filter (where sched='A') a_total, sum(amount) filter (where sched='B') b_total,
    sum(amount) filter (where sched='C') c_total, sum(amount) filter (where sched='D') d_total, sum(amount) filter (where sched='F') f_total
  from tx_modern group by 1) s using (report_id)""")
con.execute("""create or replace table h as
select report_id, balance_last_period beginning_balance, null::double h_contributions, null::double expendable_funds,
  null::double payments_made, null::double ending_balance_h, null::double unpaid_debts, null::double cycle_receipts,
  null::double cycle_disbursements, null::double ending_balance from reports""")
show("contribution sections", f"select Section, count(*) from {pap('contrib')} where regexp_matches(coalesce(Section, ''), '^I{{1,2}}[A-Z]?$') or Section is null group by 1 order by 2 desc")
show("contribution rows skipped (columns shifted)", f"select left(Section, 20), count(*) from {pap('contrib')} where not regexp_matches(coalesce(trim(Section), ''), '^(I{{1,2}}[A-Z]?)?$') group by 1 order by 2 desc limit 15")
show("filer totals vs itemized", "select year(end_date) y, round(sum(monetary)/1e6,1) filer_monetary_m from reports group by 1 order by 1")
con.execute("alter table reports drop column monetary"); con.execute("alter table reports drop column inkind")
