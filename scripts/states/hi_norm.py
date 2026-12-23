"""Hawaii: read the Campaign Spending Commission's files on the state open data portal (states/hi/*.parquet, made by
csv_pull.py hi) into the shared tables reports, g, h, tx_modern and tx_legacy. Run by build.py with exec().

The files cover candidates (cc*) and noncandidate committees (nc*) from late 2006 on: contributions received (A),
expenditures (B, and for noncandidate committees B1 contributions made and B2 other spending), other receipts (C)
and loans (D). Items carry the committee's registration number and election period but no report id, so each
committee's items are grouped into one report per election period.
"""
HI = "states/hi"
def hp(name):
    return f"read_parquet('{HI}/{name}.parquet')"
con.execute(r"""create or replace macro hdate(x) as sane(coalesce(try_cast(left(trim(x), 10) as date),
  try_cast(try_strptime(trim(x), '%m/%d/%Y %H:%M:%S') as date), try_cast(try_strptime(trim(x), '%m/%d/%Y') as date)))""")
addr = '"Address 1" a1, "Address 2" a2, "City" city, "State" st, "Zip Code" zip, "Reg No" code, "Election Period" period, "Date" dt'
con.execute(rf"""
create or replace table hi_tx as
select case when "Non-Monetary (Yes Or No)" ilike 'y%' then 'B' else 'A' end sched, 'Candidate committee' ctype, "Candidate Name" cname, "Office" office, "District" district, "Party" party,
  "Contributor Type" ptype, "Contributor Name" nm, "Employer" employer, "Occupation" occupation, "Amount" amt, "Aggregate" ytd,
  t(concat_ws(' — ', t("Non-Monetary Category"), t("Non-Monetary Description"))) detail, {addr} from {hp('ccscha')}
union all
select 'D', 'Candidate committee', "Candidate Name", "Office", "District", "Party", "Vendor Type", "Vendor Name", null, null, "Amount", null,
  t(concat_ws(' — ', t("Expenditure Category"), t("Purpose of Expenditure"), t("Authorized Use"))), {addr} from {hp('ccschb')}
union all
select 'C', 'Candidate committee', "Candidate Name", "Office", "District", "Party", "Source Type", "Source Name", null, null, "Amount", null,
  t(concat_ws(' — ', t("Category"), t("Other Receipt Description"))), {addr} from {hp('ccschc')}
union all
select 'E', 'Candidate committee', "Candidate Name", "Office", "District", "Party", "Lender Type", "Lender Name", null, null, "Loan Amount", null,
  t(concat_ws(' — ', t("Loan Type"), t("Loan Source"), t("Purpose of Loan"), case when "Forgiven" ilike 'y%' then 'Forgiven' end)), {addr} from {hp('ccschd')}
union all
select case when "Non-Monetary (Yes or No)" ilike 'y%' then 'B' else 'A' end, 'Noncandidate committee', "Noncandidate Committee Name", null, null, null,
  "Contributor Type", "Contributor Name", "Employer", "Occupation", "Amount", "Aggregate",
  t(concat_ws(' — ', t("Non-Monetary Category"), t("Non-Monetary Description"))), {addr} from {hp('ncscha')}
union all
select 'D', 'Noncandidate committee', "Noncandidate Committee Name", null, null, null, 'Candidate committee', coalesce(t("Candidate Committee Name"), t("Candidate Name")),
  null, null, "Amount", "Aggregate",
  t(concat_ws(' — ', 'Contribution to ' || t("Candidate Name"), t("Office"), t("Non-Monetary Description"))), {addr} from {hp('ncschb1')}
union all
select 'D', 'Noncandidate committee', "Noncandidate Committee Name", null, null, null, "Vendor Type", "Vendor Name", null, null, "Amount", null,
  t(concat_ws(' — ', t("Expenditure Category"), t("Purpose of Expenditure"),
     case when "Independent Expenditure" ilike 'y%' then 'Independent expenditure ' || coalesce(t("Support/Oppose"), '') || ' ' || coalesce(t("Candidate Name(s)"), '') end)), {addr}
from {hp('ncschb2')}
union all
select 'C', 'Noncandidate committee', "Noncandidate Committee Name", null, null, null, "Source Type", "Source Name", null, null, "Amount", null,
  t(concat_ws(' — ', t("Other Receipt Category"), t("Other Receipt Description"))), {addr} from {hp('ncschc')}
""")
con.execute("create or replace table hi_tx as select *, row_number() over () rid, coalesce(t(period), 'unknown') per from hi_tx where t(code) is not null")
con.execute(r"""
create or replace table reports as
select hash(code || '|' || per) % 9000000000000000 report_id, code || '|' || per report_uid, 'modern' era, null::varchar folder,
  t(code) committee_code, t(any_value(cname)) committee_name, any_value(ctype) committee_type,
  case when any_value(ctype) = 'Candidate committee' then t(any_value(cname)) end candidate_name,
  t(any_value(party)) party, t(any_value(office)) office, t(any_value(district)) district,
  null::boolean is_statewide, null::boolean is_general_assembly, null::boolean is_local, null::varchar fec_number,
  year(max(hdate(dt))) report_year, 'Items for the ' || per || ' election period' filing_type,
  false is_amendment, 0 amendment_count, false is_final, null::boolean no_activity,
  min(hdate(dt)) start_date, max(hdate(dt)) end_date, null::date due_date, max(hdate(dt)) filing_date,
  try_cast(max(hdate(dt)) as timestamp) submitted, per election_cycle,
  null::date cycle_start, null::date cycle_end, null::date referendum_date, null::double balance_last_period,
  null::varchar address1, null::varchar address2, null::varchar address3, null::varchar city, 'HI' state, null::varchar zip,
  null::varchar submitter_phone, null::varchar submitter_email, null::varchar account_id, null::boolean is_xml_upload
from hi_tx group by code, per
""")
log("Hawaii reports", q("select count(*), count(distinct committee_code) from reports")[0])
show("contributor types", "select ptype, count(*) from hi_tx group by 1 order by 2 desc limit 12")
con.execute(r"""
create or replace table tx_modern as
select sched, null::varchar first_name, null::varchar middle_name, t(nm) last_name, null::varchar prefix, null::varchar suffix,
  case when ptype ilike 'individual%' then true when t(ptype) is not null then false end is_individual,
  t(a1) address1, t(a2) address2, t(city) city, t(st) state, t(zip) zip, t(employer) employer, t(occupation) occupation,
  null::varchar employment_place, hdate(dt) date, n(amt) amount, n(ytd) total_to_date, detail,
  null::varchar valuation_basis, null::varchar authorizing_name, null::double loan_balance, null::varchar coborrower,
  cast(rid as varchar) record_id, dt date_raw, amt amount_raw, hash(code || '|' || per) % 9000000000000000 report_id, null::varchar folder, t(code) committee_code
from hi_tx""")
con.execute("create or replace table tx_legacy as select * from tx_modern limit 0")
log("Hawaii transactions", q("select sched, count(*), round(sum(amount)), count(*) filter (where date is null) from tx_modern group by 1 order by 1"))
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
