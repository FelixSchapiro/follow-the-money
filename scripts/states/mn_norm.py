"""Minnesota: read the Campaign Finance Board downloads (states/mn/*.parquet, made by csv_pull.py mn) into the shared tables
reports, g, h, tx_modern and tx_legacy. Run by build.py with exec().

The Board publishes itemized items over $200 (contributions received, general expenditures and contributions made,
independent expenditures), each tagged with the committee and year but not with the report it came from. So each
committee's items are grouped into one report per year. Donors are given with ZIP code and employer, not a street address.
"""
MN = "states/mn"
def mnp(name):
    return f"read_parquet('{MN}/{name}.parquet')"
con.execute(r"""create or replace macro mdate(x) as sane(coalesce(try_cast(try_strptime(trim(x), '%m/%d/%Y') as date),
  try_cast(left(trim(x), 10) as date), try_cast(try_strptime(trim(x), '%m/%d/%Y %I:%M:%S %p') as date)))""")
con.execute(rf"""
create or replace table mn_tx as
select case when "In kind?" ilike 'y%' or "In kind?" ilike 't%' then 'B' when "Receipt type" ilike '%loan%' then 'E'
            when "Receipt type" ilike 'contribution' or "Receipt type" is null then 'A' else 'C' end sched,
  t("Recipient reg num") code, t("Recipient") cname, t("Recipient type") ctype, t("Recipient subtype") csub, "Year" yr,
  t("Contributor") nm, t("Contrib type") ptype, null::varchar city, null::varchar st, t("Contrib zip") zip, t("Contrib Employer name") employer,
  "Receipt date" dt, "Amount" amt,
  t(concat_ws(' — ', case when t("Receipt type") not ilike 'contribution' then t("Receipt type") end, t("In-kind descr"),
     case when t("Contrib Reg Num") is not null then 'Registered committee ' || t("Contrib Reg Num") end)) detail
from {mnp('contributions')}
union all by name
select 'D' sched, t("Committee reg num") code, t("Committee name") cname, t("Entity type") ctype, t("Entity sub-type") csub, "Year" yr,
  t("Vendor name") nm, null ptype, t("Vendor city") city, t("Vendor state") st, t("Vendor zip") zip, null employer, "Date" dt, "Amount" amt,
  t(concat_ws(' — ', t("Purpose"), case when t("Type") is not null then t("Type") end, t("In-kind descr"),
     case when t("Affected committee name") is not null then 'For ' || t("Affected committee name") end)) detail
from {mnp('expenditures')}
union all by name
select 'D' sched, t("Spender Reg Num") code, t("Spender") cname, t("Spender type") ctype, t("Spender sub-type") csub, "Year" yr,
  t("Vendor name") nm, null ptype, t("Vendor city") city, t("Vendor State") st, t("Vendor zip") zip, null employer, "Date" dt, "Amount" amt,
  t(concat_ws(' — ', 'Independent expenditure', case when "For /Against" ilike 'for%' then 'Supporting' when "For /Against" ilike 'again%' then 'Opposing' end
     || ' ' || t("Affected Comte Name"), t("Purpose"))) detail
from {mnp('independent')}
""")
con.execute("create or replace table mn_tx as select *, row_number() over () rid, coalesce(try_cast(yr as int), year(mdate(dt))) y from mn_tx where code is not null")
con.execute(r"""
create or replace table reports as
select hash(code || '|' || y) % 9000000000000000 report_id, code || '|' || y report_uid, 'modern' era, null::varchar folder,
  code committee_code, any_value(cname) committee_name,
  case any_value(ctype) when 'PCC' then 'Candidate committee' when 'PTU' then case any_value(csub) when 'CAU' then 'Party caucus committee'
      when 'SPU' then 'State party unit' else 'Party unit' end
    when 'PCF' then case any_value(csub) when 'PC' then 'Political committee' when 'PF' then 'Political fund'
      when 'IEC' then 'Independent expenditure committee' when 'IEF' then 'Independent expenditure fund' when 'BC' then 'Ballot question committee'
      when 'BF' then 'Ballot question fund' when 'PCN' then 'Political committee (nonprofit)' when 'PFN' then 'Political fund (nonprofit)'
      else 'Political committee or fund' end
    else t(concat_ws(' · ', any_value(ctype), any_value(csub))) end committee_type,
  case when any_value(ctype) = 'PCC' then any_value(cname) end candidate_name,
  null::varchar party, null::varchar office, null::varchar district,
  null::boolean is_statewide, null::boolean is_general_assembly, null::boolean is_local, null::varchar fec_number,
  y report_year, case when bool_or(detail like 'Independent expenditure%') and not bool_or(sched <> 'D') then 'Independent expenditures, ' || y
    else 'Items over $200 reported in ' || y end filing_type,
  false is_amendment, 0 amendment_count, false is_final, null::boolean no_activity,
  make_date(y, 1, 1) start_date, make_date(y, 12, 31) end_date, null::date due_date, max(mdate(dt)) filing_date,
  try_cast(max(mdate(dt)) as timestamp) submitted, cast(y as varchar) election_cycle,
  null::date cycle_start, null::date cycle_end, null::date referendum_date, null::double balance_last_period,
  null::varchar address1, null::varchar address2, null::varchar address3, null::varchar city, 'MN' state, null::varchar zip,
  null::varchar submitter_phone, null::varchar submitter_email, null::varchar account_id, null::boolean is_xml_upload
from mn_tx where y between 1980 and year(current_date) + 1 group by code, y
""")
log("Minnesota reports", q("select count(*), count(distinct committee_code) from reports")[0])
show("committee types", "select committee_type, count(*), count(distinct committee_code) from reports group by 1 order by 2 desc limit 15")
show("receipt types", f"""select "Receipt type", "In kind?", count(*) from {mnp('contributions')} group by all order by 3 desc limit 15""")
con.execute(r"""
create or replace table tx_modern as
select sched, null::varchar first_name, null::varchar middle_name, nm last_name, null::varchar prefix, null::varchar suffix,
  case when ptype ilike 'individual%' then true when ptype is not null then false end is_individual,
  null::varchar address1, null::varchar address2, city, st state, zip, employer, null::varchar occupation,
  null::varchar employment_place, mdate(dt) date, n(amt) amount, null::double total_to_date, detail,
  null::varchar valuation_basis, null::varchar authorizing_name, null::double loan_balance, null::varchar coborrower,
  cast(rid as varchar) record_id, dt date_raw, amt amount_raw, hash(code || '|' || y) % 9000000000000000 report_id, null::varchar folder, code committee_code
from mn_tx where y between 1980 and year(current_date) + 1""")
con.execute("create or replace table tx_legacy as select * from tx_modern limit 0")
log("Minnesota transactions", q("select sched, count(*), round(sum(amount)), count(*) filter (where date is null) from tx_modern group by 1 order by 1"))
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
