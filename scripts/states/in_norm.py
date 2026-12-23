"""Indiana: read the Election Division's yearly bulk files (states/in/<year>_<type>data.parquet, made by csv_pull.py in)
into the shared tables reports, g, h, tx_modern and tx_legacy. Run by build.py with exec().

The files list transactions by committee (FileNumber) without the report they came from, so each committee's items
are grouped into one report per year. A record marked Amended = Y was replaced by a later version; those go into a
matching superseded group, so totals use only the current version while the replaced one stays searchable.
"""
IN = "states/in"
def inp(kind):
    return f"read_parquet('{IN}/*_{kind}data.parquet', union_by_name=true)"
con.execute(r"""create or replace macro idate(x) as sane(coalesce(try_cast(left(trim(x), 10) as date),
  try_cast(try_strptime(trim(x), '%m/%d/%Y %I:%M:%S %p') as date), try_cast(try_strptime(trim(x), '%m/%d/%Y') as date)))""")
con.execute(rf"""
create or replace table in_tx as
select case when Type ilike '%kind%' then 'B' when Type ilike '%loan%' then 'E' when Type ilike '%interest%' or Type ilike '%misc%' or Type ilike '%refund%' then 'C' else 'A' end sched,
  t(FileNumber) code, t(Committee) cname, t(CommitteeType) ctype, t(CandidateName) cand, ContributorType ptype, Name nm, Address addr, City city, State st, Zip zip,
  Occupation occupation, ContributionDate dt, Amount amt, t(concat_ws(' — ', t(Type), t(Description), case when t(Received_By) is not null then 'Received by ' || t(Received_By) end)) detail, Amended
from {inp('contribution')} where coalesce(Type, '') not ilike 'debt%'   -- debts owed are not money received
union all by name
select 'D' sched, t(FileNumber) code, t(Committee) cname, t(CommitteeType) ctype, t(CandidateName) cand, null ptype, Name nm, Address addr, City city, State st, Zip zip,
  Occupation occupation, Expenditure_Date dt, Amount amt,
  t(concat_ws(' — ', t(ExpenditureType), t(ExpenditureCode), t(Purpose), t(Description), case when t(OfficeSought) is not null then 'Office: ' || t(OfficeSought) end)) detail, Amended
from {inp('expenditure')}
""")
con.execute("""create or replace table in_tx as select *, row_number() over () rid, (coalesce(Amended, '') ilike 'y%' or trim(coalesce(Amended, '')) = '1') superseded, year(idate(dt)) y
  from in_tx where code is not null""")
con.execute(r"""
create or replace table reports as
select hash(code || '|' || coalesce(y, 0) || '|' || superseded) % 9000000000000000 report_id, code || '|' || coalesce(y, 0) report_uid, 'modern' era, null::varchar folder,
  code committee_code, any_value(cname) committee_name, any_value(ctype) committee_type, any_value(cand) candidate_name,
  null::varchar party, null::varchar office, null::varchar district,
  null::boolean is_statewide, null::boolean is_general_assembly, null::boolean is_local, null::varchar fec_number,
  y report_year, case when superseded then 'Items reported in ' || coalesce(cast(y as varchar), 'an unknown year') || ' (replaced by amendments)'
    else 'Items reported in ' || coalesce(cast(y as varchar), 'an unknown year') end filing_type,
  superseded is_amendment, case when superseded then -1 else 0 end amendment_count, false is_final, null::boolean no_activity,
  make_date(coalesce(y, 1900), 1, 1) start_date, make_date(coalesce(y, 1900), 12, 31) end_date, null::date due_date, max(idate(dt)) filing_date,
  try_cast(max(idate(dt)) as timestamp) submitted, cast(y as varchar) election_cycle,
  null::date cycle_start, null::date cycle_end, null::date referendum_date, null::double balance_last_period,
  null::varchar address1, null::varchar address2, null::varchar address3, null::varchar city, 'IN' state, null::varchar zip,
  null::varchar submitter_phone, null::varchar submitter_email, null::varchar account_id, null::boolean is_xml_upload
from in_tx group by code, y, superseded
""")
log("Indiana reports", q("select count(*), count(distinct committee_code), count(*) filter (where amendment_count < 0) from reports")[0])
show("committee types", "select committee_type, count(*), count(distinct committee_code) from reports group by 1 order by 2 desc limit 15")
show("contribution types", f"select Type, count(*) from {inp('contribution')} group by 1 order by 2 desc limit 15")
con.execute(r"""
create or replace table tx_modern as
select sched, null::varchar first_name, null::varchar middle_name, t(nm) last_name, null::varchar prefix, null::varchar suffix,
  case when ptype ilike 'individual%' then true when t(ptype) is not null then false end is_individual,
  t(addr) address1, null::varchar address2, t(city) city, t(st) state, t(zip) zip, null::varchar employer, t(occupation) occupation,
  null::varchar employment_place, idate(dt) date, n(amt) amount, null::double total_to_date, detail,
  null::varchar valuation_basis, null::varchar authorizing_name, null::double loan_balance, null::varchar coborrower,
  cast(rid as varchar) record_id, dt date_raw, amt amount_raw, hash(code || '|' || coalesce(y, 0) || '|' || superseded) % 9000000000000000 report_id,
  null::varchar folder, code committee_code
from in_tx""")
con.execute("create or replace table tx_legacy as select * from tx_modern limit 0")
log("Indiana transactions", q("select sched, count(*), round(sum(amount)) from tx_modern group by 1 order by 1"))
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
