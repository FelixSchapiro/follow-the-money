"""New Mexico: read the Secretary of State's CFIS data download (states/nm/<year>_con|exp.parquet, made by nm_pull.py)
into the shared tables reports, g, h, tx_modern and tx_legacy. Run by build.py with exec().

Each row carries the committee (OrgID), the report it was filed on (name, period and filing date) and an Amended flag.
Reports are rebuilt from those; a record marked Amended goes into a matching superseded report so totals use only
the current version. The current system's downloads start with 2020.
"""
NM = "states/nm"
def nmp(kind):
    return f"read_parquet('{NM}/*_{kind}.parquet', union_by_name=true)"
con.execute(r"""create or replace macro ndate(x) as sane(coalesce(try_cast(left(trim(x), 10) as date),
  try_cast(try_strptime(trim(x), '%m/%d/%Y %I:%M:%S %p') as date), try_cast(try_strptime(trim(x), '%m/%d/%Y') as date)))""")
con.execute(rf"""
create or replace table nm_tx as
select case when "Contribution Type" ilike '%kind%' then 'B' when "Contribution Type" ilike '%loan%' then 'E'
            when "Contribution Type" ilike '%monetary%' or "Contribution Type" ilike '%contribution%' or "Contribution Type" is null then 'A' else 'C' end sched,
  t(OrgID) code, t("Committee Name") cname, t("Report Entity Type") ctype,
  t(concat_ws(' ', t("Candidate First Name"), t("Candidate Middle Name"), t("Candidate Last Name"), t("Candidate Suffix"))) cand,
  "First Name" f, "Middle Name" m, "Last Name" l, "Prefix" p, "Suffix" s, "Contributor Code" ptype,
  "Contributor Address Line 1" a1, "Contributor Address Line 2" a2, "Contributor City" city, "Contributor State" st, "Contributor Zip Code" zip,
  "Contributor Employer" employer, "Contributor Occupation" occupation, "Transaction Date" dt, "Transaction Amount" amt,
  t(concat_ws(' — ', t("Contribution Type"), t("Description"))) detail, "Transaction ID" rid,
  "Report Name" rname, "Start of Period" pstart, "End of Period" pend, "Filed Date" filed, "Election" election, "Amended" amended
from {nmp('con')} where not coalesce("Report Entity Type" ilike 'Contributions%', false)
-- About 0.3% of rows have a stray quote mark in the street address that pushes every later field two columns right.
-- They are read back into place here.
union all by name
select case when "Report Entity Type" ilike '%kind%' then 'B' when "Report Entity Type" ilike '%loan%' then 'E' else 'A' end sched,
  t(OrgID) code, t("Candidate Last Name") cname, t("Committee Name") ctype,
  t(concat_ws(' ', t("Candidate Prefix"), t("Candidate First Name"), t("Candidate Middle Name"))) cand,
  "First Name" f, "Middle Name" m, "Last Name" l, "Prefix" p, "Suffix" s, "Contribution Type" ptype,
  replace("Contributor Address Line 1", '"', '') a1, null a2, "Contributor State" city, "Contributor Zip Code" st, "Description" zip,
  "Occupation Comment" employer, "Employment Information Requested" occupation, "Transaction Date" dt, "Transaction Amount" amt,
  t(concat_ws(' — ', t("Report Entity Type"), t("Check Number"))) detail, "Filed Date" rid,
  "Start of Period" rname, "End of Period" pstart, "Contributor Code" pend, "Election" filed, "Report Name" election, 'N' amended
from {nmp('con')} where "Report Entity Type" ilike 'Contributions%'
union all by name
select 'D' sched, t(OrgID) code, t("Committee Name") cname, t("Report Entity Type") ctype,
  t(concat_ws(' ', t("Candidate First Name"), t("Candidate Middle Name"), t("Candidate Last Name"), t("Candidate Suffix"))) cand,
  "Payee First Name" f, "Payee Middle Name" m, "Payee Last Name" l, "Payee Prefix" p, "Payee Suffix" s, null ptype,
  "Payee Address 1" a1, "Payee Address 2" a2, "Payee City" city, "Payee State" st, "Payee Zip Code" zip, null employer, null occupation,
  "Expenditure Date" dt, "Expenditure Amount" amt,
  t(concat_ws(' — ', t("Expenditure Type"), t("Purpose"), t("Description"), t("Reason"), t("Stance"))) detail, "Expenditure ID" rid,
  "Report Name" rname, "Start of Period" pstart, "End of Period" pend, "Filed Date" filed, "Election" election, "Amended" amended
from {nmp('exp')}
""")
con.execute("""create or replace table nm_tx as select *, (coalesce(amended, '') ilike 'y%' or trim(coalesce(amended, '')) in ('1', 'true', 'True')) superseded,
  concat_ws('|', code, coalesce(t(rname), ''), coalesce(cast(ndate(pstart) as varchar), ''), coalesce(cast(ndate(pend) as varchar), ''), coalesce(cast(ndate(filed) as varchar), '')) ruid
  from nm_tx where code is not null""")
con.execute(r"""
create or replace table reports as
select hash(ruid || '|' || superseded) % 9000000000000000 report_id, ruid report_uid, 'modern' era, null::varchar folder,
  code committee_code, any_value(cname) committee_name, any_value(ctype) committee_type, nullif(any_value(cand), '') candidate_name,
  null::varchar party, null::varchar office, null::varchar district,
  null::boolean is_statewide, null::boolean is_general_assembly, null::boolean is_local, null::varchar fec_number,
  year(coalesce(any_value(ndate(pend)), any_value(ndate(filed)))) report_year,
  coalesce(t(any_value(rname)), 'Report') || case when superseded then ' (replaced by amendments)' else '' end filing_type,
  superseded is_amendment, case when superseded then -1 else 0 end amendment_count, false is_final, null::boolean no_activity,
  any_value(ndate(pstart)) start_date, any_value(ndate(pend)) end_date, null::date due_date, any_value(ndate(filed)) filing_date,
  try_cast(any_value(ndate(filed)) as timestamp) submitted, t(any_value(election)) election_cycle,
  null::date cycle_start, null::date cycle_end, null::date referendum_date, null::double balance_last_period,
  null::varchar address1, null::varchar address2, null::varchar address3, null::varchar city, 'NM' state, null::varchar zip,
  null::varchar submitter_phone, null::varchar submitter_email, null::varchar account_id, null::boolean is_xml_upload
from nm_tx group by ruid, code, superseded
""")
# A committee's name and type are taken from its most common spelling, leaving out the few rows whose columns are shifted.
con.execute(r"""create or replace table nm_names as select code, mode(cname) nm, mode(ctype) ty from nm_tx
  where not regexp_matches(coalesce(cname, ''), '^[A-Z][a-z]{2} +[0-9]{1,2} [0-9]{4}') and coalesce(ctype, '') not ilike 'contributions%' group by 1""")
con.execute("""create or replace table reports as select r.* replace (coalesce(n.nm, r.committee_name) as committee_name, coalesce(n.ty, r.committee_type) as committee_type)
  from reports r left join nm_names n on n.code = r.committee_code""")
log("New Mexico reports", q("select count(*), count(distinct committee_code), count(*) filter (where amendment_count < 0) from reports")[0])
show("committee types", "select committee_type, count(*), count(distinct committee_code) from reports group by 1 order by 2 desc limit 12")
show("contribution types", f'select "Contribution Type", count(*) from {nmp("con")} group by 1 order by 2 desc limit 12')
show("amended values", "select amended, count(*) from nm_tx group by 1 order by 2 desc limit 6")
con.execute(r"""
create or replace table tx_modern as
select sched, t(f) first_name, t(m) middle_name, t(l) last_name, t(p) prefix, t(s) suffix,
  case when ptype ilike 'individual%' then true when t(ptype) is not null then false end is_individual,
  t(a1) address1, t(a2) address2, t(city) city, t(st) state, t(zip) zip, t(employer) employer, t(occupation) occupation,
  null::varchar employment_place, ndate(dt) date, n(amt) amount, null::double total_to_date, detail,
  null::varchar valuation_basis, null::varchar authorizing_name, null::double loan_balance, null::varchar coborrower,
  t(rid) record_id, dt date_raw, amt amount_raw, hash(ruid || '|' || superseded) % 9000000000000000 report_id, null::varchar folder, code committee_code
from nm_tx""")
con.execute("create or replace table tx_legacy as select * from tx_modern limit 0")
log("New Mexico transactions", q("select sched, count(*), round(sum(amount)), count(*) filter (where date is null) from tx_modern group by 1 order by 1"))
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
