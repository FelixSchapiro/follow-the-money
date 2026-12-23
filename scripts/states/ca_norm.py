"""California: read the Cal-Access raw export (states/ca/*.parquet, made by ca_pull.py) into the shared tables
reports, g, h, tx_modern and tx_legacy. Run by build.py with exec().

Each filing (FILING_ID) can have several amendments (AMEND_ID); only the newest amendment of each filing is kept.
Memo lines (MEMO_CODE X) and Schedule G (payments made by agents, already counted in the agent's Schedule E line)
are left out so money isn't counted twice. Form 497 late contributions are repeated on the next Form 460, so their
reports are labeled as 24-hour reports and kept out of totals. Payments with no date of their own (common on Schedule E) take the statement's closing date.
Cal-Access publishes city, state and ZIP for donors,
but no street address.
"""
CA = "states/ca"
def cap(name):
    return f"read_parquet('{CA}/{name}.parquet')"
con.execute(r"""create or replace macro cdate(x) as sane(coalesce(try_cast(try_strptime(trim(x), '%m/%d/%Y %I:%M:%S %p') as date),
  try_cast(try_strptime(trim(x), '%m/%d/%Y') as date)))""")
con.execute(r"create or replace macro cnm(f, l) as t(concat_ws(' ', t(f), t(l)))")

# Newest amendment of each filing.
con.execute(rf"""create or replace table ca_latest as
select FILING_ID fid, max(try_cast(AMEND_ID as int)) amend from (
  select FILING_ID, AMEND_ID from {cap('rcpt_cd')} union all select FILING_ID, AMEND_ID from {cap('expn_cd')}
  union all select FILING_ID, AMEND_ID from {cap('loan_cd')} union all select FILING_ID, AMEND_ID from {cap('s497_cd')}
  union all select FILING_ID, AMEND_ID from {cap('cvr_campaign_disclosure_cd')}) group by 1""")
con.execute(rf"""create or replace table ca_filer as
select FILING_ID fid, min(FILER_ID) filer_id from {cap('filer_filings_cd')} group by 1""")
con.execute(rf"""create or replace table ca_cvr as
select c.* from {cap('cvr_campaign_disclosure_cd')} c join ca_latest l on l.fid = c.FILING_ID and l.amend = try_cast(c.AMEND_ID as int)
qualify row_number() over (partition by c.FILING_ID order by c.REC_TYPE) = 1""")

# Committee names and types (newest record of each).
con.execute(rf"""create or replace table ca_cmte as
select n.code, n.nm, n.city, n.st, n.zip, ty.ftype from
 (select FILER_ID code, any_value(t(concat_ws(' ', t(NAMT), t(NAMF), t(NAML), t(NAMS))) order by cdate(EFFECT_DT) desc nulls last) nm,
    any_value(t(CITY) order by cdate(EFFECT_DT) desc nulls last) city, any_value(t(ST) order by cdate(EFFECT_DT) desc nulls last) st,
    any_value(t(ZIP4) order by cdate(EFFECT_DT) desc nulls last) zip
  from {cap('filername_cd')} group by 1) n
left join (select f.FILER_ID code, any_value(t(y.DESCRIPTION) order by cdate(f.EFFECT_DT) desc nulls last) ftype
  from {cap('filer_to_filer_type_cd')} f join {cap('filer_types_cd')} y on y.FILER_TYPE = f.FILER_TYPE
  where y.DESCRIPTION not in ('ALL FILERS', ' NOT DEFINED', 'TREASURER/RESPONSIBLE OFFICER') group by 1) ty using (code)""")

def latest_rows(tab):
    return f"(select x.* from {cap(tab)} x join ca_latest l on l.fid = x.FILING_ID and l.amend = try_cast(x.AMEND_ID as int) where coalesce(x.MEMO_CODE, '') <> 'X')"

con.execute(rf"""
create or replace table ca_tx as
select case when FORM_TYPE = 'C' then 'B' when FORM_TYPE = 'I' or FORM_TYPE like 'F401%' or FORM_TYPE not in ('A', 'A-1', 'F496P3') then 'C' else 'A' end sched,
  FILING_ID fid, ENTITY_CD ent, CTRIB_NAMF f, CTRIB_NAML l, CTRIB_NAMT p, CTRIB_NAMS s, CTRIB_CITY city, CTRIB_ST st, CTRIB_ZIP4 zip,
  CTRIB_EMP employer, CTRIB_OCC occupation, RCPT_DATE dt, AMOUNT amt, CUM_YTD ytd,
  t(concat_ws(' — ', t(CTRIB_DSCR), case FORM_TYPE when 'F496P3' then 'Received for independent expenditures' when 'I' then 'Miscellaneous increase to cash' end)) detail,
  concat_ws('|', FILING_ID, LINE_ITEM, FORM_TYPE, TRAN_ID) id
from {latest_rows('rcpt_cd')}
union all by name
select 'D' sched, FILING_ID fid, ENTITY_CD ent, PAYEE_NAMF f, PAYEE_NAML l, PAYEE_NAMT p, PAYEE_NAMS s, PAYEE_CITY city, PAYEE_ST st, PAYEE_ZIP4 zip,
  null employer, null occupation, EXPN_DATE dt, AMOUNT amt, CUM_YTD ytd,
  t(concat_ws(' — ', t(EXPN_DSCR), case when FORM_TYPE = 'D' then 'Contribution or expenditure for a candidate or measure'
     when FORM_TYPE in ('F461P5', 'F465P3') then 'Independent expenditure' end,
     case when t(CAND_NAML) is not null then 'Candidate: ' || cnm(CAND_NAMF, CAND_NAML) end, case when t(BAL_NAME) is not null then 'Measure: ' || t(BAL_NAME) end,
     case SUP_OPP_CD when 'S' then 'Support' when 'O' then 'Oppose' end)) detail,
  concat_ws('|', FILING_ID, LINE_ITEM, FORM_TYPE, TRAN_ID) id
from {latest_rows('expn_cd')} where FORM_TYPE <> 'G'
union all by name
select 'E' sched, FILING_ID fid, ENTITY_CD ent, LNDR_NAMF f, LNDR_NAML l, LNDR_NAMT p, LNDR_NAMS s, LOAN_CITY city, LOAN_ST st, LOAN_ZIP4 zip,
  LOAN_EMP employer, LOAN_OCC occupation, LOAN_DATE1 dt, LOAN_AMT1 amt, null ytd, t(concat_ws(' — ', 'Loan received', t(LOAN_RATE))) detail,
  concat_ws('|', FILING_ID, LINE_ITEM, FORM_TYPE, TRAN_ID) id
from {latest_rows('loan_cd')} where FORM_TYPE = 'B1'
union all by name
select case when FORM_TYPE = 'F497P2' then 'D' else 'A' end sched, FILING_ID fid, ENTITY_CD ent, ENTY_NAMF f, ENTY_NAML l, ENTY_NAMT p, ENTY_NAMS s,
  ENTY_CITY city, ENTY_ST st, ENTY_ZIP4 zip, CTRIB_EMP employer, CTRIB_OCC occupation, CTRIB_DATE dt, AMOUNT amt, null ytd,
  t(concat_ws(' — ', case when FORM_TYPE = 'F497P2' then 'Late contribution made' else 'Late contribution received' end,
     case when t(CAND_NAML) is not null then 'Candidate: ' || cnm(CAND_NAMF, CAND_NAML) end)) detail,
  concat_ws('|', FILING_ID, LINE_ITEM, FORM_TYPE, TRAN_ID) id
from {latest_rows('s497_cd')}
""")
log("California transactions read", q("select sched, count(*) from ca_tx group by 1 order by 1"))

con.execute(r"""
create or replace table reports as
with f as (select fid from ca_tx group by 1)
select hash(f.fid) % 9000000000000000 report_id, f.fid report_uid, 'modern' era, null::varchar folder,
  t(coalesce(fl.filer_id, c.FILER_ID)) committee_code,
  coalesce(cm.nm, t(concat_ws(' ', t(c.FILER_NAMF), t(c.FILER_NAML)))) committee_name, cm.ftype committee_type,
  case when cm.ftype like 'CANDIDATE%' then coalesce(cnm(c.CAND_NAMF, c.CAND_NAML), cm.nm) else cnm(c.CAND_NAMF, c.CAND_NAML) end candidate_name,
  null::varchar party, t(c.OFFIC_DSCR) office, t(concat_ws(' ', t(c.JURIS_DSCR), t(c.DIST_NO))) district,
  null::boolean is_statewide, null::boolean is_general_assembly, null::boolean is_local, null::varchar fec_number,
  year(coalesce(cdate(c.THRU_DATE), cdate(c.RPT_DATE))) report_year,
  case c.FORM_TYPE when 'F460' then 'Form 460 recipient committee statement' when 'F450' then 'Form 450 short statement'
    when 'F497' then 'Form 497 24-hour late contribution report' when 'F496' then 'Form 496 24-hour independent expenditure report'
    when 'F461' then 'Form 461 independent expenditure and major donor statement' when 'F465' then 'Form 465 independent expenditure report'
    when 'F401' then 'Form 401 slate mailer statement' when 'F425' then 'Form 425 semi-annual statement of no activity'
    when 'F498' then 'Form 498 slate mailer late payment report' else coalesce(c.FORM_TYPE, 'Filing') end filing_type,
  coalesce(try_cast(c.AMEND_ID as int), 0) > 0 is_amendment, coalesce(try_cast(c.AMEND_ID as int), 0) amendment_count,
  c.STMT_TYPE in ('TS', 'T') is_final, null::boolean no_activity,
  cdate(c.FROM_DATE) start_date, cdate(c.THRU_DATE) end_date, null::date due_date, cdate(c.RPT_DATE) filing_date,
  try_cast(cdate(c.RPT_DATE) as timestamp) submitted, t(cast(year(coalesce(cdate(c.ELECT_DATE), cdate(c.THRU_DATE))) as varchar)) election_cycle,
  null::date cycle_start, null::date cycle_end, null::date referendum_date, null::double balance_last_period,
  null::varchar address1, null::varchar address2, null::varchar address3, coalesce(cm.city, t(c.FILER_CITY)) city, 'CA' state,
  coalesce(cm.zip, t(c.FILER_ZIP4)) zip, null::varchar submitter_phone, null::varchar submitter_email, null::varchar account_id, null::boolean is_xml_upload
from f left join ca_cvr c on c.FILING_ID = f.fid left join ca_filer fl on fl.fid = f.fid
  left join ca_cmte cm on cm.code = coalesce(fl.filer_id, c.FILER_ID)
""")
# A late-contribution transaction whose filing has no cover page is still a 24-hour report.
con.execute(r"""update reports set filing_type = 'Form 497 24-hour late contribution report'
  where filing_type = 'Filing' and report_uid in (select FILING_ID from read_parquet('states/ca/s497_cd.parquet'))""")
log("California reports", q("select count(*), count(distinct committee_code), count(*) filter (where committee_code is null) from reports")[0])
show("filing types", "select filing_type, count(*) from reports group by 1 order by 2 desc limit 15")
show("committee types", "select committee_type, count(*), count(distinct committee_code) from reports group by 1 order by 2 desc limit 15")

con.execute(r"""
create or replace table tx_modern as
select x.sched, case when x.ent = 'IND' then t(x.f) end first_name, null::varchar middle_name,
  case when x.ent = 'IND' then t(x.l) else t(concat_ws(' ', t(x.f), t(x.l))) end last_name,
  case when x.ent = 'IND' then t(x.p) end prefix, case when x.ent = 'IND' then t(x.s) end suffix,
  case when x.ent = 'IND' then true when x.ent is not null then false end is_individual,
  null::varchar address1, null::varchar address2, t(x.city) city, t(x.st) state, t(x.zip) zip, t(x.employer) employer, t(x.occupation) occupation,
  null::varchar employment_place, coalesce(cdate(x.dt), r.end_date) date, n(x.amt) amount, n(x.ytd) total_to_date, x.detail,
  null::varchar valuation_basis, null::varchar authorizing_name, null::double loan_balance, null::varchar coborrower,
  x.id record_id, x.dt date_raw, x.amt amount_raw, hash(x.fid) % 9000000000000000 report_id, null::varchar folder, r.committee_code
from ca_tx x join reports r on r.report_uid = x.fid where r.committee_code is not null""")
con.execute("create or replace table tx_legacy as select * from tx_modern limit 0")
con.execute("drop table ca_tx")
log("California transactions", q("select sched, count(*), round(sum(amount)) from tx_modern group by 1 order by 1"))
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

# Treasurers from the cover pages and statements of organization, for the Connections map.
con.execute(rf"""
create or replace table reg_people as
select distinct code, 'treasurer' role, nm || ', treasurer' name, nm k, left(regexp_replace(coalesce(zip, ''), '[^0-9]', '', 'g'), 5) zip5, null::varchar email from (
  select r.committee_code code, cnm(c.TRES_NAMF, c.TRES_NAML) nm, c.TRES_ZIP4 zip from ca_cvr c join reports r on r.report_uid = c.FILING_ID
  union all
  select t(coalesce(fl.filer_id, s.FILER_ID)), cnm(s.TRES_NAMF, s.TRES_NAML), s.TRES_ZIP4 from {cap('cvr_so_cd')} s left join ca_filer fl on fl.fid = s.FILING_ID)
where code is not null and nm is not null and nm not ilike '%same%'
""")
log("California treasurers", q("select count(*), count(distinct code) from reg_people")[0])
