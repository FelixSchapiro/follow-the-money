"""Illinois: read the State Board of Elections' disclosure files (states/il/*.parquet, made by
il_pull.py) into the shared tables reports, g, h, tx_modern and tx_legacy. Run by build.py with exec().

How Illinois maps onto the shared layout:
  reports   <- FiledDocs (one row per filed document: D-2 quarterly, A-1 large-contribution report, B-1, Final...)
  g, h      <- D2Totals (receipts, spending, funds available, debts)
  tx A      <- Receipts part 1 (individual contributions) and part 2 (transfers in from committees)
  tx B      <- Receipts part 5 (in-kind)
  tx C      <- Receipts part 4 (other receipts)
  tx E      <- Receipts part 3 (loans received)
  tx D      <- Expenditures parts 6-9 (transfers out, loans made, expenditures, independent expenditures)
"""
IL = "states/il"
def ilp(name):
    return f"read_parquet('{IL}/{name}.parquet')"

con.execute(f"""create or replace table il_cand as
  select l.CommitteeID cid, any_value(t(concat_ws(' ', c.FirstName, c.LastName)) order by try_cast(c.ID as bigint) desc) candidate,
    any_value(t(c.Office) order by try_cast(c.ID as bigint) desc) office, any_value(t(c.District) order by try_cast(c.ID as bigint) desc) district,
    any_value(t(c.PartyAffiliation) order by try_cast(c.ID as bigint) desc) cparty
  from {ilp('CmteCandidateLinks')} l join {ilp('Candidates')} c on c.ID = l.CandidateID group by 1""")
con.execute(rf"""
create or replace table reports as
select try_cast(f.ID as bigint) report_id, null::varchar report_uid, 'modern' era, null::varchar folder,
  t(f.CommitteeID) committee_code, t(c.Name) committee_name, t(c.TypeOfCommittee) committee_type,
  k.candidate candidate_name, coalesce(t(c.PartyAffiliation), k.cparty) party, k.office, k.district,
  null::boolean is_statewide, null::boolean is_general_assembly, null::boolean is_local, null::varchar fec_number,
  try_cast(f.ElectionYear as int) report_year, case when f.DocName = 'A-1' then 'A-1 large contribution report' when f.DocName = 'Pre-election' then 'Pre-election large contribution report'
       when f.DocName = 'B-1' then 'B-1 independent expenditure report' else t(f.DocName) end filing_type,
  b(f.Amend) is_amendment, case when b(f.Archived) then -1 else 0 end amendment_count,
  coalesce(lower(f.DocName) like '%final%', false) or lower(coalesce(c.Status, '')) like '%final%' is_final, null::boolean no_activity,
  sane(d(f.RptPdBegDate)) start_date, sane(d(f.RptPdEndDate)) end_date, null::date due_date, sane(d(f.RcvdDateTime)) filing_date,
  try_cast(sane(ts(f.RcvdDateTime)) as timestamp) submitted, t(f.ElectionYear) election_cycle,
  null::date cycle_start, null::date cycle_end, null::date referendum_date, null::double balance_last_period,
  t(c.Address1) address1, t(c.Address2) address2, t(c.Address3) address3, t(c.City) city, t(c.State) state, t(c.Zip) zip,
  null::varchar submitter_phone, null::varchar submitter_email, null::varchar account_id, null::boolean is_xml_upload,
  b(f.Archived) archived
from {ilp('FiledDocs')} f left join {ilp('Committees')} c on c.ID = f.CommitteeID left join il_cand k on k.cid = f.CommitteeID
where try_cast(f.ID as bigint) is not null
""")
log("Illinois filed documents", q("select count(*), count(distinct committee_code) from reports")[0])
show("filing types", "select filing_type, is_amendment, count(*) from reports group by all order by 3 desc")
show("committee types", "select committee_type, count(*), count(distinct committee_code) from reports group by all order by 2 desc")

con.execute(f"""create or replace table g as select try_cast(FiledDocID as bigint) report_id,
  null::double a_count, n(IndivContribI) a_total, null::double b_count, n(InKindI) b_total,
  null::double unitemized_count, n(IndivContribNI) unitemized_total, n(InKindNI) unitemized_inkind_total,
  null::double contributions_count, n(TotalReceipts) contributions_total,
  coalesce(n(OtherRctI), 0) + coalesce(n(OtherRctNI), 0) other_receipts, n(TotalExpend) expenditures, null::double inkind_and_expenditures,
  coalesce(n(LoanRcvI), 0) + coalesce(n(LoanRcvNI), 0) loans_received, null::double loans_paid, null::double loan_balance
from {ilp('D2Totals')} where try_cast(FiledDocID as bigint) is not null""")
con.execute(f"""create or replace table h as select try_cast(FiledDocID as bigint) report_id,
  n(BegFundsAvail) beginning_balance, n(TotalReceipts) h_contributions, null::double expendable_funds,
  n(TotalExpend) payments_made, n(EndFundsAvail) ending_balance_h, n(TotalDebts) unpaid_debts,
  null::double cycle_receipts, null::double cycle_disbursements, n(EndFundsAvail) ending_balance
from {ilp('D2Totals')} where try_cast(FiledDocID as bigint) is not null""")

# Receipts columns: the dictionary spells the second address line "Addresss2"; take whichever exists.
rcols = [c[0] for c in con.execute(f"describe select * from {ilp('Receipts')}").fetchall()]
addr2 = "Addresss2" if "Addresss2" in rcols else "Address2"
con.execute(rf"""
create or replace table tx_modern as
select case left(trim(D2Part), 1) when '1' then 'A' when '2' then 'A' when '5' then 'B' when '3' then 'E' else 'C' end sched,
  t(FirstName) first_name, null::varchar middle_name, t(LastOnlyName) last_name, null::varchar prefix, null::varchar suffix,
  t(FirstName) is not null is_individual,
  case when not coalesce(b(RedactionRequested), false) then t(Address1) end address1, case when not coalesce(b(RedactionRequested), false) then t({addr2}) end address2, t(City) city, t(State) state, t(Zip) zip,
  t(Employer) employer, t(Occupation) occupation, null::varchar employment_place,
  sane(d(RcvDate)) date, n(Amount) amount, n(AggregateAmount) total_to_date,
  t(concat_ws(' ', case left(trim(D2Part), 1) when '2' then 'Transfer in.' when '4' then 'Other receipt.' end, Description,
     case when t(VendorLastOnlyName) is not null then concat('Vendor: ', concat_ws(' ', t(VendorFirstName), t(VendorLastOnlyName))) end)) detail,
  null::varchar valuation_basis, null::varchar authorizing_name, n(LoanAmount) loan_balance, null::varchar coborrower,
  t(ID) record_id, t(RcvDate) date_raw, t(Amount) amount_raw,
  try_cast(FiledDocID as bigint) report_id, null::varchar folder, t(CommitteeID) committee_code
from {ilp('Receipts')}
-- Illinois lets some filers' contributors (for example judges and police officers) ask that their street address be withheld;
-- RedactionRequested marks them, and their street lines are left out here.
union all by name
select 'D' sched, t(FirstName) first_name, null middle_name, t(LastOnlyName) last_name, null prefix, null suffix,
  t(FirstName) is not null is_individual,
  case when not coalesce(b(RedactionRequested), false) then t(Address1) end address1, case when not coalesce(b(RedactionRequested), false) then t(Address2) end address2, t(City) city, t(State) state, t(Zip) zip,
  null employer, null occupation, null employment_place, sane(d(ExpendedDate)) date, n(Amount) amount, n(AggregateAmount) total_to_date,
  t(concat_ws(' ', case left(trim(D2Part), 1) when '6' then 'Transfer out.' when '7' then 'Loan made.' when '9' then 'Independent expenditure.' end, Purpose,
     case when t(CandidateName) is not null then concat('Candidate: ', t(CandidateName), coalesce(' (' || t(Office) || ')', ''),
       case when b(Supporting) then ', supporting' when b(Opposing) then ', opposing' else '' end) end)) detail,
  null valuation_basis, null authorizing_name, null loan_balance, null coborrower,
  t(ID) record_id, t(ExpendedDate) date_raw, t(Amount) amount_raw,
  try_cast(FiledDocID as bigint) report_id, null folder, t(CommitteeID) committee_code
from {ilp('Expenditures')}
""")
con.execute("create or replace table tx_legacy as select * from tx_modern limit 0")
log("Illinois transactions", q("select sched, count(*), round(sum(amount)) from tx_modern group by 1 order by 1"))
show("receipt parts", f"select D2Part, Archived, count(*) from {ilp('Receipts')} group by all order by 3 desc limit 20")
show("A-1 vs quarterly repeats", """
  select count(*) a1_rows, count(*) filter (where exists (select 1 from tx_modern q join reports rq using (report_id)
      where q.committee_code = x.committee_code and q.sched = x.sched and q.amount = x.amount and q.date = x.date
        and q.last_name is not distinct from x.last_name and rq.filing_type not like 'A-1%' )) repeated
  from tx_modern x join reports r using (report_id) where r.filing_type like 'A-1%' and x.date >= date '2022-01-01'""")

# Officers (treasurer, chair and others) for the Connections map.
con.execute(rf"""
create or replace table reg_people as
select t(l.CommitteeID) code, case when o.Title ilike '%treas%' then 'treasurer' else 'officers' end role,
  t(concat_ws(' ', t(o.FirstName), t(o.LastName))) || coalesce(', ' || t(o.Title), '') name,
  t(concat_ws(' ', t(o.FirstName), t(o.LastName))) k, left(regexp_replace(coalesce(o.Zip, ''), '[^0-9]', '', 'g'), 5) zip5, null::varchar email
from {ilp('CmteOfficerLinks')} l join {ilp('Officers')} o on o.ID = l.OfficerID
union all
select t(CommitteeID), case when Title ilike '%treas%' then 'treasurer' else 'officers' end,
  t(concat_ws(' ', t(FirstName), t(LastName))) || coalesce(', former ' || t(Title), ', former officer'),
  t(concat_ws(' ', t(FirstName), t(LastName))), left(regexp_replace(coalesce(Zip, ''), '[^0-9]', '', 'g'), 5), null
from {ilp('PrevOfficers')}
""")
log("Illinois officers", q("select role, count(*) from reg_people group by 1"))
