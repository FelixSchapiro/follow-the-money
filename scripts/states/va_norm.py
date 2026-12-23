"""Virginia: read SBE's raw CSVs (norm/<folder>/...) into the shared tables reports, g, h,
tx_modern and tx_legacy. Run by build.py with exec(), so it shares build.py's names (con, q, log, RAW...)."""
modern = sorted(d for d in os.listdir(RAW) if re.fullmatch(r"\d{4}_\d{2}", d))
# Modern files are read together, so every folder must share one header per file name.
for fn in ["Report.csv"] + [f"Schedule{x}.csv" for x in "ABCDEFGHI"]:
    heads = {}
    for d_ in modern:
        p_ = os.path.join(RAW, d_, fn)
        if os.path.exists(p_):
            heads.setdefault(open(p_, encoding="utf-8").readline().strip(), []).append(d_)
    if len(heads) > 1:
        sys.exit(f"Header for {fn} differs between folders: " + "; ".join(f"{len(v)} folders like {v[0]}" for v in heads.values()))
legacy = sorted(d for d in os.listdir(RAW) if re.fullmatch(r"\d{4}", d))
log("folders", len(modern), "modern,", len(legacy), "legacy")

def csv(path):
    return f"read_csv('{path}', all_varchar=true, header=true, quote='\"', escape='\"', strict_mode=false, null_padding=true, parallel=false, ignore_errors=true, store_rejects=true, filename=true)"

# ---------- modern reports ----------
con.execute("create or replace table rep_raw as select * from " +
            f"read_csv('{RAW}/20*_*/Report.csv', all_varchar=true, header=true, strict_mode=false, null_padding=true, parallel=false, ignore_errors=true, store_rejects=true, filename=true)")
con.execute(r"""
create or replace table reports as
select
  try_cast(ReportId as bigint) report_id, t(ReportUID) report_uid, 'modern' era,
  regexp_extract(filename, '(\d{4}_\d{2})') folder,
  t(CommitteeCode) committee_code, t(CommitteeName) committee_name, t(CommitteeType) committee_type,
  t(CandidateName) candidate_name, t(Party) party, t(OfficeSought) office, t(District) district,
  b(IsStateWide) is_statewide, b(IsGeneralAssembly) is_general_assembly, b(IsLocal) is_local,
  t(FecNumber) fec_number, try_cast(ReportYear as int) report_year,
  t(FilingType) filing_type, b(IsAmendment) is_amendment, try_cast(AmendmentCount as int) amendment_count,
  b(IsFinalReport) is_final, b(NoActivity) no_activity,
  d(StartDate) start_date, d(EndDate) end_date, d(DueDate) due_date, d(FilingDate) filing_date,
  ts(SubmittedDate) submitted, t(ElectionCycle) election_cycle,
  d(ElectionCycleStartDate) cycle_start, d(ElectionCycleEndDate) cycle_end,
  d(DateOfReferendum) referendum_date, n(BalanceLastReportingPeriod) balance_last_period,
  t(AddressLine1) address1, t(AddressLine2) address2, t(AddressLine3) address3,
  t(City) city, t(StateCode) state, t(ZipCode) zip,
  t(SubmitterPhone) submitter_phone, t(SubmitterEmail) submitter_email,
  t(AccountId) account_id, b(IsXmlUpload) is_xml_upload
from rep_raw where try_cast(ReportId as bigint) is not null
""")
log("modern reports", q("select count(*) from reports")[0][0])


# ---------- diagnostics for the build log (no personal data) ----------
show("filing types", "select filing_type, is_amendment, count(*) from reports group by all order by 3 desc")
show("committee types", "select committee_type, count(*), count(distinct committee_code) from reports group by all order by 2 desc")
show("rows per report_uid", "select n, count(*) from (select report_uid, count(*) n from reports where era='modern' group by 1) group by 1 order by 1")
show("rows per committee+period+type", "select n, count(*) from (select committee_code, start_date, end_date, filing_type, count(*) n from reports where era='modern' group by all) group by 1 order by 1 limit 12")
show("uid example", "select report_uid, report_id, filing_type, is_amendment, amendment_count, start_date, end_date, submitted, folder from reports where report_uid in (select report_uid from reports where era='modern' group by 1 having count(*) > 2 limit 2) order by 1, submitted")
show("period example", "select committee_code, report_uid, report_id, filing_type, is_amendment, amendment_count, start_date, end_date, submitted from reports where (committee_code, start_date, end_date) in (select (committee_code, start_date, end_date) from reports where era='modern' and filing_type='Report' group by all having count(*) > 2 limit 2) order by 1, submitted")
show("null dates", "select count(*) filter (where start_date is null), count(*) filter (where end_date is null), count(*) filter (where submitted is null) from reports")
show("offices", "select office, count(*) from reports group by 1 order by 2 desc limit 30")
show("cycles", "select election_cycle, count(*) from reports group by 1 order by 1 desc limit 30")
show("parties", "select party, count(*) from reports group by 1 order by 2 desc limit 15")

# ---------- modern schedules ----------
def modern_sched(s):
    return f"read_csv('{RAW}/20*_*/Schedule{s}.csv', all_varchar=true, header=true, strict_mode=false, null_padding=true, parallel=false, ignore_errors=true, store_rejects=true, filename=true)"

PERSON = r"""
  t(FirstName) first_name, t(MiddleName) middle_name, t(LastOrCompanyName) last_name, t(Prefix) prefix, t(Suffix) suffix,
  b(IsIndividual) is_individual, t(AddressLine1) address1, t(AddressLine2) address2, t(City) city, t(StateCode) state, t(ZipCode) zip,
"""
parts = {
 "A": f"""select 'A' sched, {PERSON} t(NameOfEmployer) employer, t(OccupationOrTypeOfBusiness) occupation,
        t(PrimaryCityAndStateOfEmploymentOrBusiness) employment_place, d(TransactionDate) date, n(Amount) amount,
        n(TotalToDate) total_to_date, null detail, null valuation_basis, null authorizing_name, null loan_balance,
        null coborrower, t(ScheduleAId) record_id, t(TransactionDate) date_raw, t(Amount) amount_raw, ReportId, filename from {modern_sched('A')}""",
 "B": f"""select 'B', {PERSON} t(NameOfEmployer), t(OccupationOrTypeOfBusiness), t(PrimaryCityAndStateOfEmploymentOrBusiness),
        d(TransactionDate), n(Amount), n(TotalToDate), t(ProductOrService), t(ValuationBasis), null, null, null,
        t(ScheduleBId), t(TransactionDate) date_raw, t(Amount) amount_raw, ReportId, filename from {modern_sched('B')}""",
 "C": f"""select 'C', {PERSON} null, null, null, d(TransactionDate), n(Amount), null, t(ReceiptType), null, null, null, null,
        t(ScheduleCId), t(TransactionDate) date_raw, t(Amount) amount_raw, ReportId, filename from {modern_sched('C')}""",
 "D": f"""select 'D', {PERSON} null, null, null, d(TransactionDate), n(Amount), null, t(ItemOrService), null, t(AuthorizingName), null, null,
        t(ScheduleDId), t(TransactionDate) date_raw, t(Amount) amount_raw, ReportId, filename from {modern_sched('D')}""",
 "E": f"""select 'E', t(LenderFirstName), t(LenderMiddleName), t(LenderLastOrCompanyName), t(LenderPrefix), t(LenderSuffix),
        b(LenderIsIndividual), t(LenderAddressLine1), t(LenderAddressLine2), t(LenderCity), t(LenderState), t(LenderZipCode),
        null, null, null, d(TransactionDate), n(Amount), null, t(TransactionType), null, null, n(LoanBalance),
        t(concat_ws(' ', CoBorrowerFirstName, CoBorrowerMiddleName, CoBorrowerLastOrCompanyName, CoBorrowerSuffix,
          case when t(CoBorrowerLastOrCompanyName) is not null then concat('(', concat_ws(', ', t(CoBorrowerAddressLine1), t(CoBorrowerAddressLine2), t(CoBorrowerCity), t(CoBorrowerState), t(CoBorrowerZipCode)), ')') end)),
        t(ScheduleEId), t(TransactionDate) date_raw, t(Amount) amount_raw, ReportId, filename from {modern_sched('E')}""",
 "F": f"""select 'F', {PERSON} null, null, null, d(TransactionDate), n(Amount), null, t(PurposeOfObligation), null, null, null, null,
        t(ScheduleFId), t(TransactionDate) date_raw, t(Amount) amount_raw, ReportId, filename from {modern_sched('F')}""",
 "I": f"""select 'I', {PERSON} null, null, null, d(TransactionDate), n(Amount), null, t(TypeOfDisposition), null, t(AuthorizingName), null, null,
        t(ScheduleIId), t(TransactionDate) date_raw, t(Amount) amount_raw, ReportId, filename from {modern_sched('I')}""",
}
con.execute("create or replace table tx_modern as " + " union all ".join(parts.values()))
con.execute(r"""
create or replace table tx_modern as
select x.* exclude (ReportId, filename),
  try_cast(x.ReportId as bigint) report_id, regexp_extract(x.filename, '(\d{4}_\d{2})') folder,
  r.committee_code
from tx_modern x left join reports r on r.report_id = try_cast(x.ReportId as bigint)
""")
log("modern transactions", q("select sched, count(*) from tx_modern group by 1 order by 1"))

# ---------- modern summaries (G, H) ----------
con.execute(f"""create or replace table g as select try_cast(ReportId as bigint) report_id,
  n(ScheduleACount) a_count, n(ScheduleATotal) a_total, n(ScheduleBCount) b_count, n(ScheduleBTotal) b_total,
  n(UnItemizedCount) unitemized_count, n(UnItemizedTotal) unitemized_total, n(UnItemizedInKindTotal) unitemized_inkind_total,
  n(AllContributionsCount) contributions_count, n(AllContributionsTotal) contributions_total,
  n(ScheduleCTotal) other_receipts, n(ScheduleDTotal) expenditures, n(TotalInKindAndExpenditures) inkind_and_expenditures,
  n(LoansReceivedTotal) loans_received, n(LoansPaidTotal) loans_paid, n(NewLoanBalance) loan_balance
from {modern_sched('G')}""")
con.execute(f"""create or replace table h as select try_cast(ReportId as bigint) report_id,
  n(BeginningBalance) beginning_balance, n(ContributionsReceived) h_contributions, n(TotalExpendableFunds) expendable_funds,
  n(TotalPaymentsMade) payments_made, n(ExpendableFundsBalance) ending_balance_h, n(TotalUnPaidDebts) unpaid_debts,
  n(TotalReceiptsThisElectionCycle) cycle_receipts, n(TotalDisbursements) cycle_disbursements, n(EndingBalance) ending_balance
from {modern_sched('H')}""")

# ---------- legacy (1999-2011) ----------
LEG = {
 "committeecode": "committee_code", "committeename": "committee_name", "committeetypecode": "committee_type",
 "committeetype": "committee_type", "reportyear": "report_year", "reportduedate": "due_date", "reportcode": "report_code",
 "reportstartdate": "start_date", "reportdate": "start_date", "reportendingdate": "end_date", "filingtype": "filing_type",
 "amendedcount": "amendment_count", "datereceived": "filing_date", "filingstatus": "filing_status",
 "electionyear": "election_cycle", "lastname": "cand_last", "firstname": "cand_first", "middlename": "cand_middle",
 "officecode": "office", "officesubcode": "district", "party": "party", "partydesc": "party",
 "entityname": "entity_name", "entityaddress": "address1", "entitycity": "city", "entitystate": "state", "entityzip": "zip",
 "entityoccupation": "occupation", "entityplaceofbusiness": "employment_place", "entityemployer": "employer",
 "transtype": "trans_type", "transdate": "date", "transamount": "amount", "transamnt": "amount", "transaggtodate": "total_to_date",
 "transvaluebasis": "valuation_basis", "transserviceorgoods": "detail", "transitemorservice": "detail",
 "transofficer": "authorizing_name", "schedid": "sched_id", "schrecordkey": "record_id", "officerposition": "officer_position",
}
LEG_COLS = sorted(set(LEG.values()))
con.execute("create or replace table leg (" + ", ".join(f'"{c}" varchar' for c in LEG_COLS) +
            ", sched varchar, pac boolean, folder varchar, src varchar)")
leg_sum = []
for f in legacy:
    for path in sorted(glob.glob(f"{RAW}/{f}/*.csv")):
        name = os.path.basename(path)
        m = re.match(r"Schedule([A-I])(_PAC)?\.csv$", name, re.I)
        if not m:
            continue
        sched, pac = m.group(1).upper(), bool(m.group(2))
        cols = [c[0] for c in con.execute(f"describe select * from {csv(path)}").fetchall()]
        sel = {}
        for c in cols:
            k = re.sub(r"[^a-z0-9]", "", c.lower())
            if k in LEG and LEG[k] not in sel:
                sel[LEG[k]] = c
        if sched in "GH":
            leg_sum.append((path, sched, pac, f, cols))
            continue
        exprs = ", ".join(f'"{sel[c]}"' if c in sel else "null" for c in LEG_COLS)
        con.execute(f"insert into leg select {exprs}, '{sched}', {pac}, '{f}', '{name}' from {csv(path)}")
log("legacy transactions", q("select sched, count(*) from leg group by 1 order by 1"))

# legacy reports are reconstructed from Schedule H (one row per report version)
con.execute("""create or replace table leg_h (committee_code varchar, committee_name varchar, committee_type varchar,
  report_year varchar, due_date varchar, report_code varchar, start_date varchar, end_date varchar, filing_type varchar,
  amendment_count varchar, filing_date varchar, election_cycle varchar, cand_first varchar, cand_middle varchar, cand_last varchar,
  office varchar, district varchar, party varchar, pac boolean, folder varchar,
  beginning_balance varchar, ending_balance varchar, cycle_receipts varchar, cycle_disbursements varchar, unpaid_debts varchar)""")
con.execute("""create or replace table leg_g (committee_code varchar, report_code varchar, start_date varchar, end_date varchar,
  amendment_count varchar, a_total varchar, b_total varchar, unitemized_total varchar, contributions_total varchar,
  other_receipts varchar, expenditures varchar, loans_received varchar, loans_paid varchar, loan_balance varchar)""")
HCOLS = {"begincashbal": "beginning_balance", "endingbalance": "ending_balance", "totreceiptseleccycle": "cycle_receipts",
         "totaldisbeleccycle": "cycle_disbursements", "debtoutstanding": "unpaid_debts"}
GCOLS = {"sumcontriba": "a_total", "sumcontribb": "b_total", "subunitemizedcontrib": "unitemized_total",
         "totalcontrib": "contributions_total", "sumcontribc": "other_receipts", "sumexpd": "expenditures",
         "sumloansrecvde": "loans_received", "sumloanspaide": "loans_paid", "endloanbal": "loan_balance"}
for path, sched, pac, f, cols in leg_sum:
    norm = {re.sub(r"[^a-z0-9]", "", c.lower()): c for c in cols}
    g = lambda k: f'"{norm[k]}"' if k in norm else "null"
    common = lambda ks: ", ".join(g(k) for k in ks)
    if sched == "H":
        con.execute(f"""insert into leg_h select {common(['committeecode','committeename'])}, null,
          {common(['reportyear','reportduedate','reportcode','reportstartdate','reportendingdate','filingtype','amendedcount','datereceived','electionyear','firstname','middlename','lastname','officecode','officesubcode','party'])},
          {pac}, '{f}', {common(list(HCOLS))} from {csv(path)}""")
    else:
        con.execute(f"""insert into leg_g select {common(['committeecode','reportcode','reportstartdate','reportendingdate','amendedcount'])},
          {common(list(GCOLS))} from {csv(path)}""")

# legacy report ids: negative numbers so they never collide with SBE ReportIds
con.execute(r"""
create or replace table leg_reports as
select -row_number() over (order by committee_code, d(start_date), d(end_date), report_code, try_cast(amendment_count as int)) report_id,
  * from (select distinct on (committee_code, report_code, start_date, end_date, amendment_count) * from leg_h)
""")
con.execute(r"""
insert into reports (report_id, era, folder, committee_code, committee_name, committee_type, candidate_name, party, office,
  district, report_year, filing_type, is_amendment, amendment_count, start_date, end_date, due_date, filing_date, submitted, election_cycle)
select report_id, 'legacy', folder, t(committee_code), t(committee_name),
  case when pac then 'Political Action Committee' else 'Candidate Campaign Committee' end,
  t(concat_ws(' ', cand_first, cand_middle, cand_last)), t(party), t(office), t(district),
  try_cast(report_year as int), t(concat_ws(' ', report_code, filing_type)),
  coalesce(try_cast(amendment_count as int), 0) > 0, try_cast(amendment_count as int),
  d(start_date), d(end_date), d(due_date), d(filing_date), ts(filing_date), t(election_cycle)
from leg_reports
""")
con.execute(r"""
insert into g (report_id, a_total, b_total, unitemized_total, contributions_total, other_receipts, expenditures, loans_received, loans_paid, loan_balance)
select r.report_id, n(a_total), n(b_total), n(unitemized_total), n(contributions_total), n(other_receipts), n(expenditures), n(loans_received), n(loans_paid), n(loan_balance)
from leg_g x join leg_reports r on r.committee_code = x.committee_code and r.report_code is not distinct from x.report_code
  and r.start_date is not distinct from x.start_date and r.end_date is not distinct from x.end_date
  and r.amendment_count is not distinct from x.amendment_count
""")
con.execute(r"""
insert into h (report_id, beginning_balance, ending_balance, cycle_receipts, cycle_disbursements, unpaid_debts)
select report_id, n(beginning_balance), n(ending_balance), n(cycle_receipts), n(cycle_disbursements), n(unpaid_debts) from leg_reports
""")
# legacy transactions: split entity name into last/first where it looks like "Last, First"
con.execute(r"""
create or replace table tx_legacy as
select x.sched,
  case when position(',' in coalesce(entity_name,'')) > 0 then t(split_part(entity_name, ',', 2)) end first_name,
  null middle_name,
  case when position(',' in coalesce(entity_name,'')) > 0 then t(split_part(entity_name, ',', 1)) else t(entity_name) end last_name,
  null prefix, null suffix, null::boolean is_individual,
  t(x.address1) address1, null address2, t(x.city) city, t(x.state) state, t(x.zip) zip,
  t(employer) employer, t(occupation) occupation, t(employment_place) employment_place,
  d(date) date, n(amount) amount, n(total_to_date) total_to_date, t(concat_ws(' ', trans_type, detail)) detail,
  t(valuation_basis) valuation_basis, t(authorizing_name) authorizing_name, null::double loan_balance, null coborrower,
  t(record_id) record_id, t(x.date) date_raw, t(x.amount) amount_raw, r.report_id, x.folder, t(x.committee_code) committee_code
from leg x left join leg_reports r on r.committee_code = x.committee_code and r.start_date is not distinct from x.start_date
  and r.end_date is not distinct from x.end_date and r.amendment_count is not distinct from x.amendment_count
  and r.report_code is not distinct from x.report_code
""")

