"""Texas: read the Texas Ethics Commission's full CSV database (states/tx/*.parquet, made by csv_pull.py tx)
into the shared tables reports, g, h, tx_modern and tx_legacy. Run by build.py with exec().

  reports <- cover sheets (one per filed report; corrected reports carry the same period and win as the newest)
  g, h    <- totals on the cover sheet (contributions, expenditures, cash on hand, loan balance)
  tx A    <- contributions        tx C <- credits (interest, refunds)     tx D <- expenditures
  tx E    <- loans                tx F <- debts
TEC publishes contributors' city, state and ZIP but not their street address.
"""
TX = "states/tx"
def txp(name):
    return f"read_parquet('{TX}/{name}.parquet')"
con.execute(r"create or replace macro ymd(x) as sane(coalesce(try_cast(try_strptime(trim(x), '%Y%m%d') as date), d(x)))")
FT = {"COH": "Candidate or officeholder", "JCOH": "Judicial candidate or officeholder", "GPAC": "General-purpose committee",
      "SPAC": "Specific-purpose committee", "MPAC": "Monthly-filing general-purpose committee", "PTYCORP": "Party committee",
      "SCC": "State party committee", "DCE": "Direct campaign expenditure filer", "CEC": "County executive committee",
      "LEG": "Legislative caucus", "SPK": "Speaker candidate", "ASIFSPAC": "Specific-purpose committee (as if)",
      "JSPC": "Judicial specific-purpose committee", "SCPC": "State committee", "MCEC": "County executive committee"}
RT = {"SEMIJAN": "January semiannual", "SEMIJUL": "July semiannual", "E30DAYBEF": "30 days before election",
      "E08DAYBEF": "8 days before election", "FINAL": "Final", "RUNOFF": "Runoff", "PACDR": "Daily pre-election", "DAILY": "Daily pre-election"}
RT.update({f"CF{m.upper()}": f"Monthly ({m})" for m in ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]})
case_rt = "case coalesce(reportTypeCd1, formTypeCd) " + " ".join(f"when '{k}' then '{v}'" for k, v in RT.items()) + " else replace(coalesce(reportTypeCd1, formTypeCd), '_', ' ') end"
case_ft = "case filerTypeCd " + " ".join(f"when '{k}' then '{v}'" for k, v in FT.items()) + " else filerTypeCd end"
con.execute(rf"""
create or replace table reports as
select try_cast(reportInfoIdent as bigint) report_id, null::varchar report_uid, 'modern' era, null::varchar folder,
  t(filerIdent) committee_code, t(filerName) committee_name, {case_ft} committee_type,
  case when filerTypeCd in ('COH', 'JCOH', 'SPK') then t(filerName) end candidate_name, t(politicalPartyCd) party,
  coalesce(t(filerSeekOfficeDescr), t(filerSeekOfficeCd), t(filerHoldOfficeDescr), t(filerHoldOfficeCd)) office,
  coalesce(t(filerSeekOfficeDistrict), t(filerHoldOfficeDistrict)) district,
  null::boolean is_statewide, null::boolean is_general_assembly, null::boolean is_local, null::varchar fec_number,
  year(ymd(periodEndDt)) report_year,
  t(concat_ws(' ', case when formTypeCd like 'COR%' then 'Corrected' end, {case_rt})) filing_type,
  formTypeCd like 'COR%' is_amendment, case when infoOnlyFlag = 'Y' then -1 else 0 end amendment_count,
  coalesce(reportTypeCd1 = 'FINAL', false) is_final, b(noActivityFlag) no_activity,
  ymd(periodStartDt) start_date, ymd(periodEndDt) end_date, ymd(dueDt) due_date, ymd(filedDt) filing_date,
  try_cast(coalesce(ymd(receivedDt), ymd(filedDt)) as timestamp) submitted, t(cast(year(ymd(electionDt)) as varchar)) election_cycle,
  null::date cycle_start, null::date cycle_end, null::date referendum_date, null::double balance_last_period,
  t(filerStreetAddr1) address1, t(filerStreetAddr2) address2, null::varchar address3, t(filerStreetCity) city,
  t(filerStreetStateCd) state, t(filerStreetPostalCode) zip,
  null::varchar submitter_phone, null::varchar submitter_email, null::varchar account_id, null::boolean is_xml_upload,
  n(unitemizedContribAmount) unitem, n(totalContribAmount) contrib, n(totalExpendAmount) expend, n(contribsMaintainedAmount) cash,
  n(loanBalanceAmount) loanbal, n(unitemizedExpendAmount) unitem_exp
from {txp('cover')} where try_cast(reportInfoIdent as bigint) is not null
""")
log("Texas reports", q("select count(*), count(distinct committee_code) from reports")[0])
show("filing types", "select filing_type, count(*) from reports group by all order by 2 desc limit 30")

def name_cols(p):
    return (f"t({p}NameFirst) first_name, null::varchar middle_name, coalesce(t({p}NameLast), t({p}NameOrganization)) last_name, "
            f"t({p}NamePrefixCd) prefix, t({p}NameSuffixCd) suffix, coalesce({p}PersentTypeCd = 'INDIVIDUAL', t({p}NameFirst) is not null) is_individual")
con.execute(rf"""
create or replace table tx_modern as
select 'A' sched, {name_cols('contributor')}, null::varchar address1, null::varchar address2, t(contributorStreetCity) city,
  t(contributorStreetStateCd) state, t(contributorStreetPostalCode) zip, t(contributorEmployer) employer,
  t(concat_ws(', ', t(contributorOccupation), t(contributorJobTitle))) occupation, null::varchar employment_place,
  ymd(contributionDt) date, n(contributionAmount) amount, null::double total_to_date,
  t(concat_ws(' ', contributionDescr, case when schedFormTypeCd like 'A2%' or schedFormTypeCd like 'B%' then '(in-kind or pledge schedule ' || schedFormTypeCd || ')' end)) detail,
  null::varchar valuation_basis, null::varchar authorizing_name, null::double loan_balance, null::varchar coborrower,
  t(contributionInfoId) record_id, contributionDt date_raw, contributionAmount amount_raw,
  try_cast(reportInfoIdent as bigint) report_id, null::varchar folder, t(filerIdent) committee_code
from {txp('contribs')}
union all
select 'D', {name_cols('payee')}, t(payeeStreetAddr1), t(payeeStreetAddr2), t(payeeStreetCity), t(payeeStreetStateCd), t(payeeStreetPostalCode),
  null, null, null, ymd(expendDt), n(expendAmount), null,
  t(concat_ws(' — ', t(expendDescr), t(expendCatDescr))), null, null, null, null,
  t(expendInfoId), expendDt, expendAmount, try_cast(reportInfoIdent as bigint), null, t(filerIdent)
from {txp('expend')}
union all
select 'E', {name_cols('lender')}, null, null, t(lenderStreetCity), t(lenderStreetStateCd), t(lenderStreetPostalCode),
  null, null, null, ymd(loanDt), n(loanAmount), null, t(loanDescr), null, null, null, null,
  t(loanInfoId), loanDt, loanAmount, try_cast(reportInfoIdent as bigint), null, t(filerIdent)
from {txp('loans')}
""")
for fam, sched, p, dt, amt, ident, descr in [("credits", "C", "payor", "creditDt", "creditAmount", "creditInfoId", "creditDescr")]:
    try:
        con.execute(rf"""insert into tx_modern select '{sched}', {name_cols(p)}, null, null, t({p}StreetCity), t({p}StreetStateCd), t({p}StreetPostalCode),
          null, null, null, ymd({dt}), n({amt}), null, t({descr}), null, null, null, null, t({ident}), {dt}, {amt},
          try_cast(reportInfoIdent as bigint), null, t(filerIdent) from {txp(fam)}""")
    except Exception as e:
        print("DIAG", fam, "skipped:", str(e)[:300], flush=True)
con.execute("create or replace table tx_legacy as select * from tx_modern limit 0")
log("Texas transactions", q("select sched, count(*), round(sum(amount)) from tx_modern group by 1 order by 1"))

con.execute("""create or replace table g as select report_id, null::double a_count, null::double a_total, null::double b_count, null::double b_total,
  null::double unitemized_count, unitem unitemized_total, null::double unitemized_inkind_total, null::double contributions_count,
  contrib contributions_total, null::double other_receipts, expend expenditures, null::double inkind_and_expenditures,
  null::double loans_received, null::double loans_paid, loanbal loan_balance from reports""")
con.execute("""create or replace table h as select report_id, null::double beginning_balance, contrib h_contributions, null::double expendable_funds,
  expend payments_made, cash ending_balance_h, null::double unpaid_debts, null::double cycle_receipts, null::double cycle_disbursements,
  cash ending_balance from reports""")
for c in ["unitem", "contrib", "expend", "cash", "loanbal", "unitem_exp"]:
    con.execute(f"alter table reports drop column {c}")
show("info-only rows", f"select infoOnlyFlag, count(*) from {txp('contribs')} group by 1")

# Treasurers, assistant treasurers and chairs from the filer list, for the Connections map.
try:
    con.execute(rf"""
    create or replace table reg_people as
    select * from (
      select t(filerIdent) code, 'treasurer' role, t(concat_ws(' ', t(treasNameFirst), t(treasNameLast))) || ', treasurer' name,
        t(concat_ws(' ', t(treasNameFirst), t(treasNameLast))) k, left(regexp_replace(coalesce(treasStreetPostalCode, ''), '[^0-9]', '', 'g'), 5) zip5, null::varchar email
      from {txp('filers')}
      union all
      select t(filerIdent), 'treasurer', t(concat_ws(' ', t(assttreasNameFirst), t(assttreasNameLast))) || ', assistant treasurer',
        t(concat_ws(' ', t(assttreasNameFirst), t(assttreasNameLast))), left(regexp_replace(coalesce(assttreasStreetPostalCode, ''), '[^0-9]', '', 'g'), 5), null
      from {txp('filers')}
      union all
      select t(filerIdent), 'officers', t(concat_ws(' ', t(chairNameFirst), t(chairNameLast))) || ', chair',
        t(concat_ws(' ', t(chairNameFirst), t(chairNameLast))), left(regexp_replace(coalesce(chairStreetPostalCode, ''), '[^0-9]', '', 'g'), 5), null
      from {txp('filers')}) where k is not null
    """)
    log("Texas officers", q("select role, count(*) from reg_people group by 1"))
except Exception as e:
    print("DIAG Texas officers skipped:", str(e)[:300], flush=True)
