"""Georgia: read the State Ethics Commission's PeachFile bulk downloads (states/ga/<contributions|expenditures>_<year>.parquet,
made by ga_pull.py) into the shared tables reports, g, h, tx_modern and tx_legacy. Run by build.py with exec().

PeachFile files are grouped by election year and cover filings made in the system the Commission opened in 2025, plus
older reports re-entered there. Each row names the committee (Filing Entity ID), the disclosure report it was filed on and
that report's filing date. Amended reports in PeachFile add the records they change rather than repeating the whole
report (most "amended" filings hold a handful of rows), so every filing counts. Two Business Day reports list large gifts
made just before an election that appear again on the next regular report, so they are marked as 24-hour reports.
Unitemized contributions and expenditures come as rows without a name; they are counted in each report's totals only.
Some loan rows appear twice with the same transaction number; exact repeats are read once.
"""
GA = "states/ga"
def gap(kind):
    return f"(select distinct * from read_parquet('{GA}/{kind}_*.parquet', union_by_name=true))"
con.execute(r"""create or replace macro gdate(x) as sane(try_cast(try_strptime(trim(x), '%m/%d/%Y') as date))""")
con.execute(r"""create or replace macro gamt(x) as case when trim(x) like '(%' then -1 else 1 end * n(regexp_replace(x, '[()]', '', 'g'))""")
con.execute(rf"""
create or replace table ga_tx as
select case when "Transaction Sub Type" = 'Unitemized Contribution' then 'U'
            when "Transaction Type" = 'Loan Received' then 'E'
            when "Transaction Type" in ('Loan Payment', 'Loan Forgiven') then 'E'
            when "Transaction Type" ilike 'Interest%' then 'C'
            when "Transaction Sub Type" ilike 'In-Kind%' then 'B' else 'A' end sched,
  case when "Transaction Type" in ('Return Contribution', 'Loan Payment', 'Loan Forgiven') then -1 else 1 end sign,
  t("Filing Entity ID") code, t("Campaign Committee Name") cname, t("Filing Entity Name") ename,
  t(coalesce("Registration Subtype", "Registration Type")) ctype, t("Registration Type") rtype,
  t("Contributor First Name") f, t("Contributor Middle Name") m, t("Contributor Last Name") l, t("Contributor Type") ptype,
  t("Contributor Address Line 1") a1, t("Contributor Address Line 2") a2, t("Contributor Address City") city,
  t("Contributor Address State") st, t("Contributor Address Zip Code") zip,
  t("Contributor/Person Responsible for Loan Employer") employer, t("Contributor/Person Responsible for Loan Occupation") occupation,
  "Transaction Date" dt, "Transaction Amount" amt,
  t(concat_ws(' — ', t("Transaction Type"), t("Transaction Sub Type"), t("Financial Institution Name"), t("Transaction Description"),
    case when "Regulated Entity" = 'Yes' then t(concat_ws(' ', 'Regulated entity', t("Regulated Entity Name"))) end,
    t(concat_ws(' ', t("Election Type"), t("Election Year"))))) detail,
  t("Transaction Id") rid, t(coalesce("Disclosure Report Name", "Timed Report Name")) rname,
  "Disclosure Report Name" is null and "Timed Report Name" is not null timed,
  coalesce("Report Filed Date", "Timed Report Filed Date") filed, "Amended" amended
from {gap('contributions')}
union all by name
select case when "Transaction Sub Type" = 'Unitemized Expenditure' then 'V' else 'D' end sched,
  case when "Transaction Type" ilike 'Return%' then -1 else 1 end sign,
  t("Filing Entity ID") code, t("Campaign Committee Name") cname, t("Filing Entity Name") ename,
  t(coalesce("Registration Sub-Type", "Registration Type")) ctype, t("Registration Type") rtype,
  t("Payee First Name") f, t("Payee Middle Name") m, t("Payee Last Name") l, t("Payee Type") ptype,
  t("Payee Address Line 1") a1, t("Payee Address Line 2") a2, t("Payee Address City") city,
  t("Payee Address State") st, t("Payee Address Zip Code") zip, t("Payee Employer") employer, t("Payee Occupation") occupation,
  "Transaction Date" dt, "Transaction Amount" amt,
  t(concat_ws(' — ', t("Transaction Type"), t("Transaction Sub Type"), t("Purpose"), t("Transaction Description"),
    case when t("Credit Card Holder") is not null then 'card holder ' || t("Credit Card Holder") end,
    case when t("End Recipient Last Name") is not null then 'paid on to ' || t(concat_ws(' ', t("End Recipient First Name"), t("End Recipient Last Name"), t("End Recipient City"), t("End Recipient State"))) end,
    case when t("Stance") is not null then t(concat_ws(' ', t("Stance"), t("Candidate/Ballot Question/Constitutional Amendment"), t("Candidate/Measure Mentioned in the Independent Expenditure"), t("Candidate Office Sought"))) end,
    case when t("Number of Unitemized Transactions") is not null then t("Number of Unitemized Transactions") || ' unitemized' end)) detail,
  t("Transaction ID") rid, t(coalesce("Report Name", "Timed Report Name")) rname,
  "Report Name" is null and "Timed Report Name" is not null timed,
  coalesce("Report Filed Date", "Timed Report Filed Date") filed, "Amended" amended
from {gap('expenditures')}
""")
con.execute(r"""create or replace table ga_tx as select *, hash('ga|' || coalesce(code, '') || '|' || coalesce(rname, 'no report') || '|' || coalesce(filed, '')) % 9000000000000000 report_id from ga_tx""")
con.execute(r"""
create or replace table reports as
select report_id, concat_ws('|', code, coalesce(rname, 'no report'), filed) report_uid, 'modern' era, null::varchar folder,
  code committee_code, coalesce(any_value(cname), any_value(ename)) committee_name, any_value(ctype) committee_type,
  case when any_value(rtype) ilike 'Candidate%' then any_value(ename) end candidate_name,
  null::varchar party, null::varchar office, null::varchar district,
  null::boolean is_statewide, null::boolean is_general_assembly, null::boolean is_local, null::varchar fec_number,
  coalesce(try_cast(regexp_extract(any_value(rname), '(20\d\d)', 1) as int), year(gdate(any_value(filed)))) report_year,
  coalesce(any_value(rname), 'Report') || case when bool_or(timed) then ' (24-hour report)' when bool_or(amended = 'Y') then ' (amendment)' else '' end filing_type,
  bool_or(amended = 'Y') is_amendment, 0 amendment_count, false is_final, null::boolean no_activity,
  min(gdate(dt)) start_date, max(gdate(dt)) end_date, null::date due_date, gdate(any_value(filed)) filing_date,
  null::timestamp submitted, null::varchar election_cycle,
  null::date cycle_start, null::date cycle_end, null::date referendum_date, null::double balance_last_period,
  null::varchar address1, null::varchar address2, null::varchar address3, null::varchar city, 'GA' state, null::varchar zip,
  null::varchar submitter_phone, null::varchar submitter_email, null::varchar account_id, null::boolean is_xml_upload
from ga_tx group by report_id, code, rname, filed
""")
con.execute(r"""create or replace table ga_names as select code, mode(coalesce(cname, ename)) nm, mode(ctype) ty from ga_tx group by 1""")
con.execute("""create or replace table reports as select r.* replace (coalesce(n.nm, r.committee_name) as committee_name, coalesce(n.ty, r.committee_type) as committee_type)
  from reports r left join ga_names n on n.code = r.committee_code""")
log("Georgia reports", q("select count(*), count(distinct committee_code), count(*) filter (where filing_type like '%24-hour%'), count(*) filter (where is_amendment) from reports")[0])
show("report names", "select rname, count(*) from ga_tx group by 1 order by 2 desc limit 20")
show("committee types", "select committee_type, count(*), count(distinct committee_code) from reports group by 1 order by 2 desc limit 12")
show("sched by type", "select sched, sign, left(detail, 60), count(*) from ga_tx group by all order by 4 desc limit 25")
con.execute(r"""
create or replace table tx_modern as
select sched, f first_name, m middle_name, l last_name, null::varchar prefix, null::varchar suffix,
  coalesce(ptype in ('Individual', 'Self'), f is not null) is_individual,
  a1 address1, a2 address2, city, st state, zip, employer, occupation,
  null::varchar employment_place, gdate(dt) date, sign * gamt(amt) amount, null::double total_to_date, detail,
  null::varchar valuation_basis, null::varchar authorizing_name, null::double loan_balance, null::varchar coborrower,
  rid record_id, dt date_raw, amt amount_raw, report_id, null::varchar folder, code committee_code
from ga_tx where sched not in ('U', 'V')""")
log("Georgia transactions", q("select sched, count(*), round(sum(amount)), count(*) filter (where date is null) from tx_modern group by 1 order by 1"))
con.execute("create or replace table tx_legacy as select * from tx_modern limit 0")
con.execute("""create or replace table g as
select r.report_id, null::double a_count, s.a a_total, null::double b_count, s.b b_total, s.uc unitemized_count,
  s.u unitemized_total, null::double unitemized_inkind_total, null::double contributions_count,
  coalesce(s.a, 0) + coalesce(s.b, 0) + coalesce(s.u, 0) contributions_total, s.c other_receipts, coalesce(s.dd, 0) + coalesce(s.v, 0) expenditures,
  null::double inkind_and_expenditures, s.e loans_received, null::double loans_paid, null::double loan_balance
from reports r left join (select report_id, sum(sign * gamt(amt)) filter (where sched='A') a, sum(sign * gamt(amt)) filter (where sched='B') b,
  sum(sign * gamt(amt)) filter (where sched='U') u, count(*) filter (where sched='U') uc,
  sum(sign * gamt(amt)) filter (where sched='C') c, sum(sign * gamt(amt)) filter (where sched='D') dd, sum(sign * gamt(amt)) filter (where sched='V') v,
  sum(sign * gamt(amt)) filter (where sched='E') e from ga_tx group by 1) s using (report_id)""")
con.execute("""create or replace table h as select report_id, null::double beginning_balance, null::double h_contributions,
  null::double expendable_funds, null::double payments_made, null::double ending_balance_h, null::double unpaid_debts,
  null::double cycle_receipts, null::double cycle_disbursements, null::double ending_balance from reports""")
