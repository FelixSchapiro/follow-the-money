"""Washington: read the Public Disclosure Commission's open data tables (states/wa/*.parquet, made by
csv_pull.py wa) into the shared tables reports, g, h, tx_modern and tx_legacy. Run by build.py with exec().

The PDC tables are transactions, each tagged with the report it came from (report_number) and the committee
(committee_id, one per candidate per election year). Reports are rebuilt from those tags. The PDC replaces
amended reports in these tables, so every report here is the current version.
"""
WA = "states/wa"
def wap(name):
    return f"read_parquet('{WA}/{name}.parquet')"
con.execute(r"create or replace macro wdate(x) as sane(try_cast(left(trim(x), 10) as date))")
con.execute(rf"""
create or replace table wa_tx as
select case when cash_or_in_kind ilike '%kind%' then 'B' else 'A' end sched, report_number, committee_id, filer_name, office, legislative_district,
  party, election_year, origin, contributor_name nm, contributor_address addr, contributor_city city, contributor_state st, contributor_zip zip,
  contributor_employer_name employer, contributor_occupation occupation, concat_ws(', ', t(contributor_employer_city), t(contributor_employer_state)) eplace,
  contributor_category cat, receipt_date dt, amount amt, t(concat_ws(' — ', t(description), t(memo))) detail, id
from {wap('contributions')}
union all by name
select 'D' sched, report_number, committee_id, filer_name, office, legislative_district, party, election_year, origin,
  recipient_name nm, recipient_address addr, recipient_city city, recipient_state st, recipient_zip zip, null employer, null occupation, null eplace,
  null cat, expenditure_date dt, amount amt, t(concat_ws(' — ', t(description), case when itemized_or_non_itemized ilike 'non%' then 'Non-itemized' end)) detail, id
from {wap('expenditures')}
union all by name
select 'E' sched, report_number, committee_id, filer_name, office, legislative_district, party, election_year, origin,
  lenders_name nm, lenders_address addr, lenders_city city, lenders_state st, lenders_zip zip, lenders_employer employer, lenders_occupation occupation, null eplace,
  null cat, receipt_date dt, amount amt, t(concat_ws(' — ', t(transaction_type), t(description))) detail, id
from {wap('loans')}
""")
con.execute(r"""
create or replace table reports as
select coalesce(try_cast(report_number as bigint), hash(report_number || committee_id) % 9000000000000000) report_id,
  t(report_number) report_uid, 'modern' era, null::varchar folder,
  t(committee_id) committee_code, t(any_value(filer_name)) committee_name, null::varchar committee_type, null::varchar candidate_name,
  t(any_value(party)) party, t(any_value(office)) office, t(any_value(legislative_district)) district,
  null::boolean is_statewide, null::boolean is_general_assembly, null::boolean is_local, null::varchar fec_number,
  try_cast(any_value(election_year) as int) report_year,
  case any_value(origin) when 'C3' then 'C3 deposit report' when 'C4' then 'C4 summary report' when 'AUB' then 'Auction report'
    when 'C6' then 'C6 independent expenditure report' else any_value(origin) end filing_type,
  false is_amendment, 0 amendment_count, false is_final, null::boolean no_activity,
  min(wdate(dt)) start_date, max(wdate(dt)) end_date, null::date due_date, max(wdate(dt)) filing_date,
  try_cast(max(wdate(dt)) as timestamp) submitted, t(any_value(election_year)) election_cycle,
  null::date cycle_start, null::date cycle_end, null::date referendum_date, null::double balance_last_period,
  null::varchar address1, null::varchar address2, null::varchar address3, null::varchar city, 'WA' state, null::varchar zip,
  null::varchar submitter_phone, null::varchar submitter_email, null::varchar account_id, null::boolean is_xml_upload
from wa_tx where t(committee_id) is not null group by report_number, committee_id
""")
# Committee details (type, candidate) come from the PDC's campaign finance summary, one row per committee and year.
con.execute(rf"""
create or replace table wa_cmte as
select t(committee_id) code, any_value(t(filer_type) order by election_year desc) ftype, any_value(t(committee_category) order by election_year desc) cat,
  any_value(t(political_committee_type) order by election_year desc) ptype, any_value(t(filer_name) order by election_year desc) nm,
  any_value(t(committee_city) order by election_year desc) city, any_value(t(committee_zip) order by election_year desc) zip,
  any_value(t(committee_address) order by election_year desc) addr
from {wap('summary')} group by 1""")
con.execute("""create or replace table reports as
select r.* exclude (committee_type, candidate_name, address1, city, zip),
  coalesce(c.ptype, c.cat, c.ftype) committee_type, case when lower(coalesce(c.ftype, '')) like '%candidate%' then r.committee_name end candidate_name,
  c.addr address1, c.city, c.zip
from reports r left join wa_cmte c on c.code = r.committee_code""")
log("Washington reports", q("select count(*), count(distinct committee_code) from reports")[0])
show("filing types", "select filing_type, count(*) from reports group by 1 order by 2 desc limit 15")
show("committee types", "select committee_type, count(*), count(distinct committee_code) from reports group by 1 order by 2 desc limit 15")
con.execute(r"""
create or replace table tx_modern as
select sched, null::varchar first_name, null::varchar middle_name, t(nm) last_name, null::varchar prefix, null::varchar suffix,
  case when cat ilike 'individual%' then true when cat is not null then false end is_individual,
  t(addr) address1, null::varchar address2, t(city) city, t(st) state, t(zip) zip, t(employer) employer, t(occupation) occupation,
  nullif(t(eplace), '') employment_place, wdate(dt) date, n(amt) amount, null::double total_to_date, detail,
  null::varchar valuation_basis, null::varchar authorizing_name, null::double loan_balance, null::varchar coborrower,
  t(id) record_id, dt date_raw, amt amount_raw,
  coalesce(try_cast(report_number as bigint), hash(report_number || committee_id) % 9000000000000000) report_id, null::varchar folder, t(committee_id) committee_code
from wa_tx where t(committee_id) is not null""")
con.execute("create or replace table tx_legacy as select * from tx_modern limit 0")
log("Washington transactions", q("select sched, count(*), round(sum(amount)) from tx_modern group by 1 order by 1"))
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
show("contributor categories", f"select contributor_category, cash_or_in_kind, count(*) from {wap('contributions')} group by all order by 3 desc limit 15")

# Treasurers from the PDC's summary table, for the Connections map.
con.execute(rf"""
create or replace table reg_people as
select distinct t(committee_id) code, 'treasurer' role, t(treasurer_name) || ', treasurer' name, t(treasurer_name) k,
  left(regexp_replace(coalesce(treasurer_zip, ''), '[^0-9]', '', 'g'), 5) zip5, null::varchar email
from {wap('summary')} where t(treasurer_name) is not null and t(committee_id) is not null
""")
log("Washington treasurers", q("select count(*) from reg_people")[0][0])
