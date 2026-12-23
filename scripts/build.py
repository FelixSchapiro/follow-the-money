"""Build Follow the Money data files from SBE's raw CSVs.

Input:  raw/<folder>/*.csv  (folders 1999..2011 legacy format, YYYY_MM modern format)
Output: site/data/  JSON summaries + Parquet files the browser queries with DuckDB-WASM.

Every row SBE publishes is kept. Each report row carries `latest` (is this the newest
version of that report?) and `kind`; totals use the newest version of regular reports
so amendments and large-contribution reports are not counted twice, while every
original stays searchable.
"""
import duckdb, glob, json, os, re, sys, datetime, shutil

RAW = "norm"
OUT = "site/data"
PQ = os.path.join(OUT, "pq")
MAX_FILE_BYTES = 40 * 1024 * 1024

os.makedirs(PQ, exist_ok=True)
con = duckdb.connect("build.duckdb")
con.execute("PRAGMA threads=4")
con.execute("SET preserve_insertion_order=false")

def log(*a):
    print(datetime.datetime.now().strftime("%H:%M:%S"), *a, flush=True)

def q(sql, *args):
    return con.execute(sql, *args).fetchall()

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

# ---------- helpers (SQL) ----------
con.execute(r"""
create or replace macro d(x) as coalesce(
  case when regexp_matches(trim(x), '^\d{5}$') and try_cast(trim(x) as int) between 30000 and 50000
       then cast(date '1899-12-30' + to_days(try_cast(trim(x) as int)) as date) end,
  case when regexp_matches(x, '^\d{4}-\d{2}-\d{2}') then try_cast(left(x, 10) as date) end,
  try_cast(try_strptime(x, '%m/%d/%Y %I:%M:%S %p') as date),
  try_cast(try_strptime(x, '%m/%d/%Y %H:%M:%S') as date),
  try_cast(try_strptime(x, '%m/%d/%Y') as date),
  try_cast(try_strptime(x, '%Y-%m-%d %H:%M:%S.%f') as date),
  try_cast(try_strptime(x, '%Y-%m-%d %H:%M:%S') as date),
  try_cast(x as date));
create or replace macro ts(x) as coalesce(
  case when regexp_matches(x, '^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}') then try_cast(left(x, 19) as timestamp) end,
  try_strptime(x, '%m/%d/%Y %I:%M:%S %p'),
  try_strptime(x, '%m/%d/%Y %H:%M:%S'),
  try_strptime(x, '%Y-%m-%d %H:%M:%S.%f'),
  try_strptime(x, '%Y-%m-%d %H:%M:%S'),
  try_cast(d(x) as timestamp));
create or replace macro n(x) as try_cast(nullif(regexp_replace(trim(x), '[$,]', '', 'g'), '') as double);
create or replace macro b(x) as case when lower(trim(x)) in ('true','1','y','yes') then true
                                     when lower(trim(x)) in ('false','0','n','no') then false end;
create or replace macro t(x) as nullif(trim(regexp_replace(x, '\s+', ' ', 'g')), '');
create or replace macro key(s) as nullif(lower(regexp_replace(coalesce(s,''), '[^A-Za-z0-9]+', ' ', 'g')), ' ');
""")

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
def show(label, sql):
    try:
        print("DIAG", label, q(sql)[:40], flush=True)
    except Exception as e:
        print("DIAG", label, "error", e, flush=True)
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

# ---------- report versions ----------
# A report's versions share committee + period + filing kind. The newest submission is `latest`.
con.execute(r"""
create or replace table reports as
select *,
  case when lower(coalesce(filing_type,'')) like '%large%' or lower(coalesce(filing_type,'')) like '%24%hour%'
            or lower(coalesce(filing_type,'')) like '%48%hour%' then 'large'
       when lower(coalesce(filing_type,'')) like '%independent%' then 'independent'
       else 'regular' end kind
from reports
""")
con.execute(r"""
create or replace table reports as
select r.*, row_number() over (
    partition by case when era = 'modern' and report_uid is not null then report_uid
      else concat_ws('|', committee_code, start_date, end_date, filing_type, kind) end
    order by coalesce(amendment_count, 0) desc, submitted desc nulls last, report_id desc) = 1 latest
from reports r
""")
log("reports", q("select era, kind, latest, count(*) from reports group by all order by all"))

# ---------- transactions table ----------
con.execute("""
create or replace table tx as
select * from (select * from tx_modern union all by name select * from tx_legacy) x
""")
con.execute(r"""
create or replace table tx as
select x.*,
  case when coalesce(x.is_individual, x.first_name is not null) and x.first_name is not null
       then t(concat_ws(' ', x.prefix, x.first_name, x.middle_name, x.last_name, x.suffix)) else x.last_name end name,
  key(concat_ws(' ', x.last_name, x.first_name)) name_key,
  left(regexp_replace(coalesce(x.zip,''), '[^0-9]', '', 'g'), 5) zip5,
  coalesce(r.latest, true) latest, coalesce(r.kind, 'regular') kind,
  coalesce(year(x.date), year(r.end_date)) AS "year"
from tx x left join (select report_id, latest, kind, end_date from reports) r using (report_id)
""")
log("tx", q("select sched, count(*), sum(amount) from tx group by 1 order by 1"))


try:
    rejects = q("select s.file_path, count(*) from reject_errors e join reject_scans s using (scan_id) group by 1 order by 2 desc")
except Exception as e:
    rejects = []
print("DIAG rejected rows by file", rejects[:50], flush=True)
show("unparsed date samples", "select sched, folder like '%_%' modern, count(*), list(distinct date_raw)[1:8] from tx where date is null group by all")
show("unparsed amount samples", "select sched, count(*), list(distinct amount_raw)[1:8] from tx where amount is null group by all")
show("tx null dates", "select sched, count(*) filter (where date is null), count(*) filter (where amount is null), count(*) filter (where committee_code is null) from tx group by 1")


# ---------- tidy labels (office names and committee types are typed differently across filings) ----------
def office_label(o):
    if not o:
        return None
    l = re.sub(r"[^a-z' ]", " ", o.lower()).replace(" '", " ").replace("' ", " ")
    l = re.sub(r"\s+", " ", l).strip()
    if not l or l in ("none", "n a", "na", "n"):
        return None
    abbr = {"hod": "House of Delegates", "sen": "Senate of Virginia", "sov": "Senate of Virginia", "bos": "Board of Supervisors",
            "sb": "School Board", "cc": "City Council", "ca": "Commonwealth's Attorney", "cwa": "Commonwealth's Attorney",
            "gov": "Governor", "ltgov": "Lieutenant Governor", "lg": "Lieutenant Governor", "ag": "Attorney General"}
    if l in abbr:
        return abbr[l]
    if "house of delegates" in l or l in ("delegate", "house", "state delegate"):
        return "House of Delegates"
    if "senate" in l and "united states" not in l and "us senate" not in l and "u s senate" not in l:
        return "Senate of Virginia"
    if "lieutenant governor" in l or "lt governor" in l:
        return "Lieutenant Governor"
    if "attorney general" in l:
        return "Attorney General"
    if l in ("governor", "governor of virginia"):
        return "Governor"
    l = re.sub(r"^member\s+", "", l)
    small = {"of", "the", "and", "at", "for", "s"}
    words = [w if w in small and i else w.capitalize() for i, w in enumerate(l.split())]
    return " ".join(words).replace("Commonwealth's", "Commonwealth's")
offices = [r[0] for r in q("select distinct office from reports where office is not null")]
con.execute("create or replace table office_map (office varchar, office_label varchar)")
con.executemany("insert into office_map values (?, ?)", [(o, office_label(o)) for o in offices])
con.execute("""create or replace table reports as select r.* exclude (office), coalesce(m.office_label, r.office) office, r.office office_as_filed
  from reports r left join office_map m using (office)""")
con.execute("""update reports set committee_type = regexp_replace(committee_type, 'Out Of State', 'Out of State')""")
show("office labels", "select office, count(*) from reports group by 1 order by 2 desc limit 25")

show("large rows repeated on regular reports", """
  select l.sched, count(*) total, count(*) filter (where exists (select 1 from tx r where r.kind='regular' and r.latest
    and r.committee_code=l.committee_code and r.sched=l.sched and r.amount=l.amount and r.date=l.date
    and r.name_key is not distinct from l.name_key)) repeated
  from tx l join reports p using (report_id) where l.kind='large' and l.latest and p.filing_type like 'Large%' group by 1""")
show("large filing types by sched", "select r.filing_type, t.sched, count(*) from tx t join reports r using (report_id) where t.kind='large' group by all order by 3 desc")

# ---------- committees ----------
con.execute(r"""
create or replace table totals as
select r.committee_code, r.election_cycle,
  sum(coalesce(g.contributions_total, g.a_total + coalesce(g.b_total,0) + coalesce(g.unitemized_total,0))) raised,
  sum(g.expenditures) spent, count(*) reports
from reports r join g using (report_id)
where r.latest and r.kind = 'regular'
group by all
""")
con.execute(r"""
create or replace table committees as
with last as (
  select distinct on (committee_code) * from reports where committee_code is not null
  order by committee_code, end_date desc nulls last, submitted desc nulls last),
cash as (
  select distinct on (committee_code) committee_code, coalesce(h.ending_balance, h.ending_balance_h) cash, r.end_date cash_date
  from reports r join h using (report_id) where r.latest and r.kind = 'regular'
  order by committee_code, r.end_date desc nulls last, r.submitted desc nulls last),
agg as (
  select committee_code, min(year(start_date)) first_year, max(year(end_date)) last_year, count(*) reports,
    max(end_date) last_period_end, max(submitted) last_submitted
  from reports group by 1),
tot as (select committee_code, sum(raised) raised, sum(spent) spent,
          list({'cycle': election_cycle, 'raised': raised, 'spent': spent} order by election_cycle) cycles
        from totals group by 1)
select l.committee_code code, l.committee_name name, l.committee_type type, l.candidate_name candidate, l.party,
  l.office, l.district, l.election_cycle latest_cycle, l.is_final terminated, l.era,
  l.city, l.state, l.fec_number,
  a.first_year, a.last_year, a.reports, a.last_period_end, a.last_submitted,
  tot.raised, tot.spent, tot.cycles, cash.cash, cash.cash_date
from last l join agg a using (committee_code) left join tot using (committee_code) left join cash using (committee_code)
""")
log("committees", q("select count(*), count(raised) from committees")[0])

# ---------- write Parquet ----------
def write_split(table, base, order, where="true"):
    """Write rows to pq/<base>_<YYYY>[_k].parquet, split so each file stays under MAX_FILE_BYTES."""
    files = []
    years = [r[0] for r in q(f"select distinct coalesce(year, 0) from {table} where {where} order by 1")]
    for y in years:
        parts = 1
        while True:
            made, too_big = [], False
            for k in range(parts):
                fn = f"{base}_{y}" + (f"_{k+1}" if parts > 1 else "") + ".parquet"
                path = os.path.join(PQ, fn)
                con.execute(f"""copy (select * exclude (grp) from (
                    select *, ntile({parts}) over (order by {order}) grp from {table}
                    where coalesce(year,0)={y} and {where}) where grp = {k+1} order by {order})
                  to '{path}' (format parquet, compression zstd, row_group_size 50000)""")
                made.append(fn)
                too_big |= os.path.getsize(path) > MAX_FILE_BYTES
            if not too_big:
                break
            for fn in made:
                os.remove(os.path.join(PQ, fn))
            parts += 1
        for fn in made:
            path = os.path.join(PQ, fn)
            lo, hi, cnt = q(f"select min(committee_code), max(committee_code), count(*) from read_parquet('{path}')")[0]
            files.append({"file": fn, "year": y, "rows": cnt, "bytes": os.path.getsize(path), "cmin": lo, "cmax": hi})
    return files

for f in glob.glob(os.path.join(PQ, "*.parquet")):
    os.remove(f)

# Transactions, ordered by committee then date so a committee's rows sit together.
con.execute("""create or replace table tx_out as
  select sched, committee_code, report_id, latest, kind, date, year, amount, total_to_date,
    name, first_name, middle_name, last_name, prefix, suffix, is_individual,
    employer, occupation, employment_place, address1, address2, city, state, zip, zip5,
    detail, valuation_basis, authorizing_name, loan_balance, coborrower, record_id, folder, name_key,
    case when date is null then date_raw end date_as_filed, case when amount is null then amount_raw end amount_as_filed
  from tx""")
tx_files = write_split("tx_out", "tx", "committee_code, date, record_id")
log("tx files", len(tx_files), sum(f["bytes"] for f in tx_files) // 1e6, "MB")

con.execute(f"""copy (select r.*, g.* exclude (report_id), h.* exclude (report_id)
  from reports r left join g using (report_id) left join h using (report_id) order by committee_code, end_date)
  to '{PQ}/reports.parquet' (format parquet, compression zstd)""")

# Donors: one row per contributor (name + ZIP), sorted by name for fast prefix search.
con.execute(r"""
create or replace table donors as
select name_key || '|' || zip5 donor_key, any_value(name order by date desc) name, name_key, zip5,
  any_value(address1 order by date desc) address1, any_value(address2 order by date desc) address2,
  any_value(city order by date desc) city, any_value(state order by date desc) state, any_value(zip order by date desc) zip,
  any_value(employer order by date desc) employer, any_value(occupation order by date desc) occupation,
  bool_or(coalesce(is_individual, true)) is_individual,
  sum(amount) filter (where latest and kind <> 'large') total, count(*) filter (where latest and kind <> 'large') gifts,
  count(distinct committee_code) recipients, min(date) first_date, max(date) last_date,
  list({'d': date, 'a': amount, 'c': committee_code, 'r': report_id, 's': sched, 'l': latest and kind <> 'large'} order by date desc) gifts_list
from tx where sched in ('A', 'B') and name_key is not null
group by name_key, zip5
""")
con.execute(f"""copy (select * from donors order by name_key, zip5) to '{PQ}/donors.parquet'
  (format parquet, compression zstd, row_group_size 20000)""")
donor_size = os.path.getsize(f"{PQ}/donors.parquet")
log("donors", q("select count(*) from donors")[0][0], donor_size // 1e6, "MB")

con.execute(r"""
create or replace table payees as
select name_key || '|' || zip5 payee_key, any_value(name order by date desc) name, name_key, zip5,
  any_value(city order by date desc) city, any_value(state order by date desc) state,
  sum(amount) filter (where latest) total, count(*) filter (where latest) payments, count(distinct committee_code) payers,
  min(date) first_date, max(date) last_date,
  list({'d': date, 'a': amount, 'c': committee_code, 'r': report_id, 'p': detail, 'l': latest} order by date desc) pay_list
from tx where sched = 'D' and name_key is not null
group by name_key, zip5
""")
con.execute(f"""copy (select * from payees order by name_key, zip5) to '{PQ}/payees.parquet'
  (format parquet, compression zstd, row_group_size 20000)""")

# Split donors/payees if too large for comfortable hosting
def split_sorted(fn, prefix):
    path = f"{PQ}/{fn}"
    if os.path.getsize(path) <= MAX_FILE_BYTES:
        return [fn]
    k = int(os.path.getsize(path) // MAX_FILE_BYTES) + 1
    out = []
    for i in range(k):
        name = f"{prefix}_{i+1}.parquet"
        con.execute(f"""copy (select * exclude (grp) from (select *, ntile({k}) over (order by name_key, zip5) grp
           from read_parquet('{path}')) where grp = {i+1} order by name_key, zip5)
           to '{PQ}/{name}' (format parquet, compression zstd, row_group_size 20000)""")
        out.append(name)
    os.remove(path)
    return out
donor_files = split_sorted("donors.parquet", "donors")
payee_files = split_sorted("payees.parquet", "payees")
def ranges(files):
    res = []
    for fn in files:
        lo, hi = q(f"select min(name_key), max(name_key) from read_parquet('{PQ}/{fn}')")[0]
        res.append({"file": fn, "min": lo, "max": hi, "bytes": os.path.getsize(f"{PQ}/{fn}")})
    return res

import registry
registry_file = registry.build(con, log, PQ, OUT)
from links import build_links
link_files = build_links(con, q, log, PQ, OUT, MAX_FILE_BYTES)
import extra
try:
    extra_files = extra.build(con, log, PQ, OUT)
except Exception as e:      # other sources must never break the SBE build
    print("DIAG extra sources failed:", repr(e), flush=True)
    extra_files = {}

# ---------- JSON summaries ----------
def dump(name, obj):
    with open(os.path.join(OUT, name), "w") as fh:
        json.dump(obj, fh, separators=(",", ":"), default=str)

def rows(sql):
    cur = con.execute(sql)
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]

dump("committees.json", rows("""select code, name, type, candidate, party, office, district, latest_cycle, terminated, era,
  first_year, last_year, reports, last_period_end, round(raised) raised, round(spent) spent, round(cash) cash, cash_date,
  [ {'c': x.cycle, 'r': round(x.raised), 's': round(x.spent)} for x in coalesce(cycles, []) ] cycles
  from committees order by coalesce(raised, 0) desc"""))

dump("trends.json", {
  "by_year": rows("""select year(r.end_date) AS "year", round(sum(raised)) raised, round(sum(spent)) spent from
     (select r.report_id, r.end_date, coalesce(g.contributions_total, 0) raised, coalesce(g.expenditures, 0) spent
      from reports r join g using (report_id) where r.latest and r.kind='regular') r
     where year(r.end_date) between 1995 and year(current_date) group by 1 order by 1"""),
  "by_type": rows("""select year(r.end_date) AS "year", coalesce(c.type, 'Unknown') type, round(sum(coalesce(g.contributions_total,0))) raised
     from reports r join g using (report_id) left join committees c on c.code = r.committee_code
     where r.latest and r.kind='regular' and year(r.end_date) between 1995 and year(current_date) group by all order by 1, 3 desc"""),
  "by_month": rows("""select strftime(date_trunc('month', date), '%Y-%m') AS "month", round(sum(amount)) amount, count(*) n
     from tx where sched='A' and latest and kind<>'large' and date >= date '2012-01-01' and date <= current_date group by 1 order by 1"""),
  "in_state": rows("""select year, round(sum(amount) filter (where upper(state)='VA')) va,
     round(sum(amount) filter (where upper(coalesce(state,''))<>'VA')) other from tx
     where sched='A' and latest and kind<>'large' and year between 1995 and year(current_date) group by 1 order by 1"""),
  "size": rows("""select year, case when amount < 250 then 'Under $250' when amount < 1000 then '$250 to $999'
       when amount < 10000 then '$1,000 to $9,999' when amount < 100000 then '$10,000 to $99,999' else '$100,000 and up' end bucket,
       round(sum(amount)) amount, count(*) n from tx
     where sched='A' and latest and kind<>'large' and year between 1995 and year(current_date) group by all order by 1"""),
})

years = [r[0] for r in q("select distinct year from tx where year between 1995 and year(current_date) order by 1 desc")]
top = {}
for y in years:
    top[str(y)] = {
      "recipients": rows(f"""select committee_code c, round(sum(amount)) a, count(*) n from tx
         where sched in ('A','B') and latest and kind<>'large' and year={y} group by 1 order by 2 desc limit 50"""),
      "donors": rows(f"""select name_key || '|' || zip5 k, any_value(name) name, any_value(city) city, any_value(state) state,
         round(sum(amount)) a, count(*) n, count(distinct committee_code) rc from tx
         where sched in ('A','B') and latest and kind<>'large' and year={y} and name_key is not null group by name_key, zip5 order by a desc limit 50"""),
      "payees": rows(f"""select name_key || '|' || zip5 k, any_value(name) name, any_value(city) city, any_value(state) state,
         round(sum(amount)) a, count(*) n, count(distinct committee_code) pc from tx
         where sched='D' and latest and year={y} and name_key is not null group by name_key, zip5 order by a desc limit 50"""),
      "employers": rows(f"""select upper(employer) e, round(sum(amount)) a, count(*) n, count(distinct name_key||zip5) people from tx
         where sched='A' and latest and kind<>'large' and year={y} and coalesce(is_individual, true)
           and employer is not null and upper(employer) not in ('SELF','SELF-EMPLOYED','SELF EMPLOYED','RETIRED','NONE','N/A','NA','NOT EMPLOYED','HOMEMAKER','INFORMATION REQUESTED')
         group by 1 order by 2 desc limit 50"""),
    }
dump("top.json", top)

dump("latest.json", rows("""select report_id, committee_code, committee_name, filing_type, kind, is_amendment, start_date, end_date, submitted,
   round(g.contributions_total) raised, round(g.expenditures) spent
   from reports r left join g using (report_id) where era='modern' order by submitted desc nulls last limit 200"""))

meta = {
  "built": datetime.datetime.utcnow().replace(microsecond=0).isoformat() + "Z",
  "sbe_latest_folder": modern[-1] if modern else None,
  "counts": dict(q("select sched, count(*) from tx group by 1")),
  "reports": q("select count(*) from reports")[0][0],
  "committees": q("select count(*) from committees")[0][0],
  "donors": q("select count(*) from donors")[0][0],
  "latest_submitted": q("select max(submitted) from reports")[0][0],
  "unreadable_rows": sum(r[1] for r in rejects),
  "years": years,
  "files": {"tx": tx_files, "reports": "reports.parquet", "donors": ranges(donor_files), "payees": ranges(payee_files), "links": link_files, "registry": registry_file, **extra_files},
}
dump("meta.json", meta)
total = sum(os.path.getsize(p) for p in glob.glob(f"{OUT}/**/*", recursive=True) if os.path.isfile(p))
log("site data bytes", total)
meta_ns = json.load(open("normalize-stats.json")) if os.path.exists("normalize-stats.json") else {}
print("NORMALIZE", {k: v for k, v in meta_ns.items() if k != "detail"})
print(json.dumps({k: v for k, v in meta.items() if k != "files"}, default=str, indent=1))

# ---------- sanity summary for the build log ----------
show("top committees", "select code, name, type, round(raised), round(spent), round(cash), last_year from committees order by raised desc nulls last limit 15")
show("by year", "select year(r.end_date) y, round(sum(g.contributions_total)/1e6,1) raised_m, count(*) from reports r join g using (report_id) where r.latest and r.kind='regular' group by 1 order by 1")
show("tx per year file", "select year, count(*) from tx group by 1 order by 1")
show("committees without totals", "select type, count(*) from committees where raised is null group by 1")
show("cycles for candidates", "select latest_cycle, count(*) from committees where candidate is not null group by 1 order by 2 desc limit 15")
