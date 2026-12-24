"""Michigan: read the MiTN CFR export (states/mi/<contribution|expenditure|receipts>_<year>.parquet, made by mi_pull.py)
into the shared tables reports, g, h, tx_modern and tx_legacy. Run by build.py with exec().

Expenditure rows with a detail number (type SUPP) itemize where part of an earlier payment went, such as the staff paid
through a payroll firm or the media bought through a consultant. They are listed, but left out of spending totals,
because the payment they break down is already counted.

Every row carries the campaign statement it was filed on (doc_seq_no, its type and year) and the committee (cfr_com_id).
Statements are rebuilt from those. When a committee files the same statement type for the same year more than once
(an amendment), the later filing holds only the records it adds or corrects (checked against the 2022 files: 838 of 856
amendments shared under a fifth of their records with the earlier filing), so every filing counts and later ones are
labeled as amendments. Late contribution reports repeat gifts that appear again on the next regular statement, so they
are marked as 24-hour reports.
"""
MI = "states/mi"
def mip(kind):
    return f"read_parquet('{MI}/{kind}_*.parquet', union_by_name=true)"
con.execute(r"""create or replace macro mdate(x) as sane(coalesce(try_cast(try_strptime(trim(x), '%m/%d/%Y') as date), try_cast(left(trim(x), 10) as date)))""")
con.execute(rf"""
create or replace table mi_tx as
select case when contribtype ilike '%kind%' then 'B' when contribtype ilike '%loan%' then 'E' else 'A' end sched,
  doc_seq_no doc, doc_stmnt_year yr, doc_type_desc dtype, cfr_com_id code, com_legal_name cname, com_type ctype,
  t(concat_ws(' ', t(can_first_name), t(can_last_name))) cand, can_political_party party, can_office_sought office, can_district_sought district,
  contributor_f_name f, contributor_l_name_or_org l, contributor_address a1, contributor_city city, contributor_state st, contributor_zip zip,
  contributor_occupation occupation, contributor_employer employer, received_date dt, amount amt, aggregate agg,
  t(concat_ws(' — ', t(contribtype), t(extra_desc))) detail, concat_ws('-', contribution_id, cont_detail_id) rid, false supp
from {mip('contribution')}
union all
select case when coalesce(contribtype, '') ilike '%kind%' or coalesce(receipttype, '') ilike '%goods/services%' then 'B'
            when coalesce(receipttype, '') ilike '%loan%' or coalesce(contribtype, '') ilike '%loan%' then 'E' else 'C' end sched,
  doc_seq_no, doc_stmnt_year, doc_type_desc, cfr_com_id, com_legal_name, com_type,
  t(concat_ws(' ', t(can_first_name), t(can_last_name))), can_political_party, can_office_sought, can_district_sought,
  payer_f_name, payer_l_name_or_org, payer_address, payer_city, payer_state, payer_zip, payer_occupation, payer_employer,
  received_date, amount, aggregate, t(concat_ws(' — ', t(receipttype), t(contribtype), t(extra_desc))), concat_ws('-', receipt_id, detail_id), false
from {mip('receipts')}
union all
select 'D', doc_seq_no, doc_stmnt_year, doc_type_desc, cfr_com_id, com_legal_name, com_type,
  null, can_political_party, can_office_sought, can_district_sought,
  payee_f_name, payee_l_name_or_org, payee_address, payee_city, payee_state, payee_zip, null, null,
  exp_date, amount, null, t(concat_ws(' — ', case when expenditure_type = 'SUPP' then 'Itemized part of a payment listed separately (not added to totals)' else t(expenditure_type) end,
    t(exp_desc), t(purpose), t(supp_opp), t(candidate), t(ballot_question))),
  concat_ws('-', expense_id, detail_id), coalesce(detail_id, '0') <> '0'
from {mip('expenditure')}
""")
con.execute(r"""create or replace table mi_docs as
select doc, any_value(code) code, any_value(yr) yr, any_value(dtype) dtype,
  coalesce(any_value(dtype), '') ilike '%late%' late,
  regexp_replace(lower(coalesce(any_value(dtype), '')), '\s*\(?amend(ment|ed)?\)?\s*', ' ', 'g') base,
  coalesce(try_cast(regexp_replace(doc, '[^0-9]', '', 'g') as bigint), 0) seq
from mi_tx where doc is not null group by doc""")
con.execute("""create or replace table mi_docs as select *, 0 amend_rank, not late and
  row_number() over (partition by code, yr, trim(base) order by seq) > 1 later from mi_docs""")
con.execute(r"""
create or replace table reports as
select hash('mi|' || d.doc) % 9000000000000000 report_id,
  d.doc report_uid, 'modern' era, null::varchar folder,
  d.code committee_code, any_value(x.cname) committee_name, any_value(x.ctype) committee_type, nullif(any_value(x.cand), '') candidate_name,
  any_value(t(x.party)) party, any_value(t(x.office)) office, any_value(t(x.district)) district,
  null::boolean is_statewide, null::boolean is_general_assembly, null::boolean is_local, null::varchar fec_number,
  try_cast(any_value(d.yr) as int) report_year,
  coalesce(t(any_value(d.dtype)), 'Statement') || case when any_value(d.late) then ' (24-hour report)' when any_value(d.later) then ' (amendment)' else '' end filing_type,
  any_value(d.later) is_amendment, any_value(d.amend_rank) amendment_count, false is_final, null::boolean no_activity,
  min(mdate(x.dt)) start_date, max(mdate(x.dt)) end_date, null::date due_date, null::date filing_date,
  null::timestamp submitted, null::varchar election_cycle,
  null::date cycle_start, null::date cycle_end, null::date referendum_date, null::double balance_last_period,
  null::varchar address1, null::varchar address2, null::varchar address3, null::varchar city, 'MI' state, null::varchar zip,
  null::varchar submitter_phone, null::varchar submitter_email, null::varchar account_id, null::boolean is_xml_upload
from mi_docs d join mi_tx x using (doc) group by d.doc, d.code
""")
con.execute(r"""create or replace table mi_names as select code, mode(cname) nm, mode(ctype) ty from mi_tx group by 1""")
con.execute("""create or replace table reports as select r.* replace (coalesce(n.nm, r.committee_name) as committee_name, coalesce(n.ty, r.committee_type) as committee_type)
  from reports r left join mi_names n on n.code = r.committee_code""")
log("Michigan reports", q("select count(*), count(distinct committee_code), count(*) filter (where amendment_count < 0), count(*) filter (where filing_type like '%24-hour%') from reports")[0])
show("statement types", "select dtype, count(*) from mi_docs group by 1 order by 2 desc limit 25")
show("committee types", "select committee_type, count(*), count(distinct committee_code) from reports group by 1 order by 2 desc limit 12")
show("sched by type", "select sched, left(detail, 60), count(*) from mi_tx group by 1, 2 order by 3 desc limit 25")
con.execute(r"""
create or replace table tx_modern as
select sched, t(f) first_name, null::varchar middle_name, t(l) last_name, null::varchar prefix, null::varchar suffix,
  case when t(f) is not null then true else false end is_individual,
  t(a1) address1, null::varchar address2, t(city) city, t(st) state, t(zip) zip, t(employer) employer, t(occupation) occupation,
  null::varchar employment_place, mdate(dt) date, n(amt) amount, n(agg) total_to_date, detail,
  null::varchar valuation_basis, null::varchar authorizing_name, null::double loan_balance, null::varchar coborrower,
  t(rid) record_id, dt date_raw, amt amount_raw, hash('mi|' || doc) % 9000000000000000 report_id, null::varchar folder, code committee_code
from mi_tx where doc is not null""")
log("Michigan transactions", q("select sched, count(*), round(sum(amount)), count(*) filter (where date is null) from tx_modern group by 1 order by 1"))
con.execute("create or replace table tx_legacy as select * from tx_modern limit 0")
con.execute("""create or replace table g as
select r.report_id, null::double a_count, s.a a_total, null::double b_count, s.b b_total, null::double unitemized_count,
  null::double unitemized_total, null::double unitemized_inkind_total, null::double contributions_count,
  coalesce(s.a, 0) + coalesce(s.b, 0) contributions_total, s.c other_receipts, s.dd expenditures, null::double inkind_and_expenditures,
  s.e loans_received, null::double loans_paid, null::double loan_balance
from reports r left join (select hash('mi|' || doc) % 9000000000000000 report_id, sum(n(amt)) filter (where sched='A') a, sum(n(amt)) filter (where sched='B') b,
  sum(n(amt)) filter (where sched='C') c, sum(n(amt)) filter (where sched='D' and not supp) dd, sum(n(amt)) filter (where sched='E') e
  from mi_tx where doc is not null group by 1) s using (report_id)""")
con.execute("""create or replace table h as select report_id, null::double beginning_balance, null::double h_contributions,
  null::double expendable_funds, null::double payments_made, null::double ending_balance_h, null::double unpaid_debts,
  null::double cycle_receipts, null::double cycle_disbursements, null::double ending_balance from reports""")
