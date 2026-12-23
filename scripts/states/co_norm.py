"""Colorado: read the Secretary of State's TRACER bulk files (states/co/<year>_<type>data.parquet, made by
csv_pull.py co) into the shared tables reports, g, h, tx_modern and tx_legacy. Run by build.py with exec().

TRACER publishes transactions, not reports. Each committee's records filed on one day are grouped into one
"report". A record later replaced by an amendment (Amended = Y) goes into a matching superseded group, so
totals use only the newest version while the replaced one stays searchable.
"""
CO = "states/co"
def cop(kind):
    return f"read_parquet('{CO}/*_{kind}data.parquet', union_by_name=true)"
con.execute(rf"""
create or replace table co_tx as
select 'contribution' src, CO_ID, CommitteeName, CommitteeType, CandidateName, Jurisdiction, FiledDate, Amended,
  case when ContributionType ilike '%non%monetary%' or ContributionType ilike '%in%kind%' then 'B'
       when ContributionType ilike 'returned%' or ContributionType ilike '%refund%' then 'C' else 'A' end sched,
  FirstName, MI, LastName, Suffix, ContributorType, Address1, Address2, City, State, Zip, Employer, Occupation,
  ContributionDate dt, ContributionAmount amt, t(concat_ws(' — ', t(ContributionType), t(ReceiptType), t(Explanation))) detail, RecordID
from {cop('contribution')}
union all by name
select 'expenditure' src, CO_ID, CommitteeName, CommitteeType, CandidateName, Jurisdiction, FiledDate, Amended, 'D' sched,
  FirstName, MI, LastName, Suffix, null ContributorType, Address1, Address2, City, State, Zip, null Employer, null Occupation,
  ExpenditureDate dt, ExpenditureAmount amt, t(concat_ws(' — ', t(ExpenditureType), t(DisbursementType), t(Explanation))) detail, RecordID
from {cop('expenditure')}
union all by name
select 'loan' src, CO_ID, CommitteeName, CommitteeType, CandidateName, Jurisdiction, FiledDate, Amended, 'E' sched,
  null FirstName, null MI, Name LastName, null Suffix, LoanSourceType ContributorType, Address1, Address2, City, State, Zip, null Employer, null Occupation,
  coalesce(LoanDate, PaymentDate) dt, coalesce(nullif(LoanAmount, ''), PaymentAmount) amt, t(concat_ws(' — ', t(Type), t(Description))) detail, RecordID
from {cop('loan')}
""")
con.execute(r"""create or replace table co_tx as select *, upper(coalesce(Amended, 'N')) = 'Y' superseded,
  concat_ws('|', CO_ID, cast(sane(d(FiledDate)) as varchar)) uid from co_tx where t(CO_ID) is not null""")
con.execute(r"""
create or replace table reports as
select hash(uid || case when superseded then '|old' else '' end) % 9000000000000000 report_id, uid report_uid, 'modern' era, null::varchar folder,
  t(any_value(CO_ID)) committee_code, t(any_value(CommitteeName order by d(FiledDate) desc)) committee_name,
  t(any_value(CommitteeType)) committee_type, t(any_value(CandidateName)) candidate_name, null::varchar party,
  null::varchar office, null::varchar district, null::boolean is_statewide, null::boolean is_general_assembly, null::boolean is_local,
  null::varchar fec_number, year(sane(d(any_value(FiledDate)))) report_year,
  case when superseded then 'Records later amended' else 'Records filed' end filing_type, superseded is_amendment,
  case when superseded then -1 else 0 end amendment_count, false is_final, null::boolean no_activity,
  null::date start_date, sane(d(any_value(FiledDate))) end_date, null::date due_date, sane(d(any_value(FiledDate))) filing_date,
  try_cast(sane(d(any_value(FiledDate))) as timestamp) submitted, cast(year(sane(d(any_value(FiledDate)))) as varchar) election_cycle,
  null::date cycle_start, null::date cycle_end, null::date referendum_date, null::double balance_last_period,
  null::varchar address1, null::varchar address2, null::varchar address3, null::varchar city, 'CO' state, null::varchar zip,
  null::varchar submitter_phone, null::varchar submitter_email, t(any_value(Jurisdiction)) account_id, null::boolean is_xml_upload
from co_tx group by uid, superseded
""")
log("Colorado filing days", q("select count(*), count(distinct committee_code) from reports")[0])
con.execute(r"""
create or replace table tx_modern as
select sched, t(FirstName) first_name, t(MI) middle_name, t(LastName) last_name, null::varchar prefix, t(Suffix) suffix,
  case when ContributorType ilike '%individual%' then true when ContributorType is not null then false end is_individual,
  t(Address1) address1, t(Address2) address2, t(City) city, t(State) state, t(Zip) zip, t(Employer) employer, t(Occupation) occupation,
  null::varchar employment_place, sane(d(dt)) date, n(amt) amount, null::double total_to_date, detail,
  null::varchar valuation_basis, null::varchar authorizing_name, null::double loan_balance, null::varchar coborrower,
  t(RecordID) record_id, dt date_raw, amt amount_raw,
  hash(uid || case when superseded then '|old' else '' end) % 9000000000000000 report_id, null::varchar folder, t(CO_ID) committee_code
from co_tx""")
con.execute("create or replace table tx_legacy as select * from tx_modern limit 0")
log("Colorado transactions", q("select sched, count(*), round(sum(amount)) from tx_modern group by 1 order by 1"))
con.execute("""create or replace table g as
select r.report_id, null::double a_count, s.a a_total, null::double b_count, s.b b_total, null::double unitemized_count,
  null::double unitemized_total, null::double unitemized_inkind_total, null::double contributions_count,
  coalesce(s.a, 0) + coalesce(s.b, 0) contributions_total, null::double other_receipts, s.dd expenditures, null::double inkind_and_expenditures,
  s.e loans_received, null::double loans_paid, null::double loan_balance
from reports r left join (select report_id, sum(amount) filter (where sched='A') a, sum(amount) filter (where sched='B') b,
  sum(amount) filter (where sched='D') dd, sum(amount) filter (where sched='E') e from tx_modern group by 1) s using (report_id)""")
con.execute("""create or replace table h as select report_id, null::double beginning_balance, null::double h_contributions,
  null::double expendable_funds, null::double payments_made, null::double ending_balance_h, null::double unpaid_debts,
  null::double cycle_receipts, null::double cycle_disbursements, null::double ending_balance from reports""")
show("contribution types", f"select ContributionType, ReceiptType, count(*) from {cop('contribution')} group by all order by 3 desc limit 20")
show("amended", "select src, superseded, count(*) from co_tx group by all")
