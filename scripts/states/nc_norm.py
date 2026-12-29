"""North Carolina: read the State Board of Elections transactions saved month by month from its transaction search
export (states/nc/nc_YYYY-MM.csv.gz, made by nc_pull.py) into the shared tables reports, g, h, tx_modern and tx_legacy.
Run by build.py with exec().

Each row names the committee (its SBoE ID) and the report it was filed on, such as "2024 Third Quarter" or
"2024 Third Quarter (Amendment)". An amendment repeats the whole report, so when one exists the original is kept as
replaced and the amendment counts. The export does not tell one amendment from the next, so exact repeats within a
committee's amended report are read once. Unitemized gifts come as rows named "Aggregated Individual Contribution";
they count in totals but have no donor. The export gives one name field, so names are kept as filed.
"""
NC = "states/nc"
con.execute(r"""create or replace macro ncdate(x) as sane(try_cast(try_strptime(trim(x), '%m/%d/%Y') as date))""")
con.execute(rf"""
create or replace table nc_raw as
select * from read_csv('{NC}/nc_*.csv.gz', all_varchar=true, header=true, union_by_name=true, null_padding=true,
  parallel=false, strict_mode=false, filename=true)
where "Committee SBoE ID" is not null""")
con.execute(r"""
create or replace table nc_tx as
select case
    when tt in ('Individual', 'Party Comm', 'Non-Party Comm', 'Nonprofit', 'Donation', 'General', 'Building Fund') then 'A'
    when tt in ('Goods and Services') then 'B'
    when tt in ('Loan', 'Outstanding Loan', 'Forgiven Loan') then 'E'
    when tt in ('Interest', 'Outside Source', 'Contrib to Reimburse') then 'C'
    else 'D' end sched,
  case when tt = 'Forgiven Loan' then -1 else 1 end sign, *
from (select t("Transction Type") tt, t("Committee SBoE ID") code, t("Committee Name") cname,
    t(Name) nm, t("Street Line 1") a1, t("Street Line 2") a2, t(City) city, t(State) st, t("Zip Code") zip,
    t("Profession/Job Title") occupation, t(coalesce("Employers Name/Specific Field", "Employer's Name/Specific Field")) employer,
    t("Report Name") rname, t(regexp_replace("Report Name", '\s*\(Amendment\)\s*$', '')) base,
    coalesce("Report Name" like '%(Amendment)', false) amended,
    "Date Occured" dt, "Amount" amt, t("Form of Payment") pay, t(Purpose) purpose, t("Candidate/Referendum Name") target,
    t("Declaration") stance, t("Committee Street 1") ca1, t("Committee City") ccity, t("Committee Zip Code") czip
  from nc_raw)""")
# Read exact repeats inside an amended report once (several amendments to one report share one name in the export).
con.execute(r"""create or replace table nc_tx as
select * from nc_tx where not amended
union all
select distinct * from nc_tx where amended""")
con.execute(r"""create or replace table nc_rep as
select code, base, bool_or(amended) has_amend from nc_tx group by 1, 2""")
con.execute(r"""create or replace table nc_tx as
select x.*, hash('nc|' || x.code || '|' || coalesce(x.rname, '')) % 9000000000000000 report_id,
  case when r.has_amend and not x.amended then -1 else 0 end amend_rank,
  coalesce(x.base ilike '%48 hour%' or x.base ilike '%48-hour%' or x.base ilike '%24 hour%' or x.base ilike '%24-hour%', false) large
from nc_tx x join nc_rep r using (code, base)""")
con.execute(r"""
create or replace table reports as
select report_id, code || '|' || coalesce(base, '') report_uid, 'modern' era, null::varchar folder,
  code committee_code, mode(cname) committee_name, null::varchar committee_type, null::varchar candidate_name,
  null::varchar party, null::varchar office, null::varchar district,
  null::boolean is_statewide, null::boolean is_general_assembly, null::boolean is_local, null::varchar fec_number,
  try_cast(regexp_extract(any_value(base), '^(\d{4})', 1) as int) report_year,
  coalesce(any_value(rname), 'Report') || case when any_value(large) then ' (24-hour report)' when any_value(amend_rank) < 0 then ' (replaced by an amendment)' else '' end filing_type,
  any_value(amended) is_amendment, any_value(amend_rank) amendment_count, false is_final, null::boolean no_activity,
  min(ncdate(dt)) start_date, max(ncdate(dt)) end_date, null::date due_date, null::date filing_date,
  null::timestamp submitted, null::varchar election_cycle,
  null::date cycle_start, null::date cycle_end, null::date referendum_date, null::double balance_last_period,
  any_value(ca1) address1, null::varchar address2, null::varchar address3, any_value(ccity) city, 'NC' state, any_value(czip) zip,
  null::varchar submitter_phone, null::varchar submitter_email, null::varchar account_id, null::boolean is_xml_upload
from nc_tx group by report_id, code, base""")
con.execute(r"""create or replace table nc_names as select code, mode(cname) nm from nc_tx group by 1""")
con.execute("""create or replace table reports as select r.* replace (coalesce(n.nm, r.committee_name) as committee_name)
  from reports r left join nc_names n on n.code = r.committee_code""")
log("North Carolina reports", q("select count(*), count(distinct committee_code), count(*) filter (where amendment_count < 0), count(*) filter (where filing_type like '%24-hour%') from reports")[0])
show("transaction types", "select tt, sched, count(*), round(sum(n(amt))) from nc_tx group by 1, 2 order by 3 desc limit 40")
show("report names", "select base, count(*) from nc_tx group by 1 order by 2 desc limit 25")
show("raw rows by file count", "select count(*), count(distinct filename) from nc_raw")
con.execute(r"""
create or replace table tx_modern as
select sched, null::varchar first_name, null::varchar middle_name, case when nm ilike 'aggregated %' then null else nm end last_name,
  null::varchar prefix, null::varchar suffix, tt in ('Individual', 'General') is_individual,
  a1 address1, a2 address2, city, st state, zip, employer, occupation,
  null::varchar employment_place, ncdate(dt) date, sign * n(amt) amount, null::double total_to_date,
  t(concat_ws(' — ', tt, case when nm ilike 'aggregated %' then nm end, purpose, pay,
    case when stance is not null then t(concat_ws(' ', stance, target)) end)) detail,
  null::varchar valuation_basis, null::varchar authorizing_name, null::double loan_balance, null::varchar coborrower,
  null::varchar record_id, dt date_raw, amt amount_raw, report_id, null::varchar folder, code committee_code
from nc_tx""")
log("North Carolina transactions", q("select sched, count(*), round(sum(amount)), count(*) filter (where date is null) from tx_modern group by 1 order by 1"))
con.execute("create or replace table tx_legacy as select * from tx_modern limit 0")
con.execute("""create or replace table g as
select r.report_id, null::double a_count, s.a a_total, null::double b_count, s.b b_total, null::double unitemized_count,
  s.u unitemized_total, null::double unitemized_inkind_total, null::double contributions_count,
  coalesce(s.a, 0) + coalesce(s.b, 0) contributions_total, s.c other_receipts, s.dd expenditures, null::double inkind_and_expenditures,
  s.e loans_received, null::double loans_paid, null::double loan_balance
from reports r left join (select report_id, sum(amount) filter (where sched='A') a, sum(amount) filter (where sched='B') b,
  sum(amount) filter (where sched='A' and last_name is null) u,
  sum(amount) filter (where sched='C') c, sum(amount) filter (where sched='D') dd, sum(amount) filter (where sched='E') e from tx_modern group by 1) s using (report_id)""")
con.execute("""create or replace table h as select report_id, null::double beginning_balance, null::double h_contributions,
  null::double expendable_funds, null::double payments_made, null::double ending_balance_h, null::double unpaid_debts,
  null::double cycle_receipts, null::double cycle_disbursements, null::double ending_balance from reports""")
