"""Print value distributions needed to design the build (no personal data printed)."""
import duckdb, glob, sys
con = duckdb.connect()
rep = "raw/20*_*/Report.csv"
con.execute(f"create view r as select * from read_csv('{rep}', all_varchar=true, union_by_name=true, filename=true, ignore_errors=false)")
q = lambda s: print(s, "\n", con.sql(s).fetchall()[:60], "\n")
q("select count(*), count(distinct ReportId), count(distinct ReportUID) from r")
q("select FilingType, IsAmendment, count(*) from r group by all order by 3 desc")
q("select CommitteeType, count(*), count(distinct CommitteeCode) from r group by all order by 2 desc")
q("select AmendmentCount, count(*) from r group by all order by 2 desc limit 15")
q("select n, count(*) from (select ReportUID, count(*) n from r group by 1) group by 1 order by 1")
q("select n, count(*) from (select CommitteeCode, StartDate, EndDate, FilingType, count(*) n from r group by all) group by 1 order by 1 limit 10")
q("select ReportUID, ReportId, CommitteeCode, StartDate, EndDate, FilingType, IsAmendment, AmendmentCount, SubmittedDate, regexp_extract(filename,'(20\\d\\d_\\d\\d)') from r where ReportUID in (select ReportUID from r group by 1 having count(*)>2 limit 2) order by 1, SubmittedDate")
q("select OfficeSought, count(*) from r group by all order by 2 desc limit 25")
q("select ElectionCycle, count(*) from r group by all order by 1 desc limit 20")
q("select Party, count(*) from r group by all order by 2 desc limit 15")
q("select min(FilingDate), max(FilingDate), min(SubmittedDate), max(SubmittedDate) from r")
for s in "ABCDEFI":
    con.execute(f"create or replace view s as select * from read_csv('raw/20*_*/Schedule{s}.csv', all_varchar=true, union_by_name=true)")
    q(f"select '{s}', count(*), count(distinct ReportId), sum(try_cast(Amount as double)) from s")
q("select count(*) from read_csv('raw/20*_*/ScheduleA.csv', all_varchar=true, union_by_name=true) a anti join r using (ReportId)")
q("select ReceiptType, count(*) from read_csv('raw/20*_*/ScheduleC.csv', all_varchar=true, union_by_name=true) group by 1 order by 2 desc limit 10")
q("select TransactionType, count(*) from read_csv('raw/20*_*/ScheduleE.csv', all_varchar=true, union_by_name=true) group by 1 order by 2 desc limit 10")
import os
tot = 0
for f in glob.glob("raw/*/*.csv"): tot += os.path.getsize(f)
print("TOTAL CSV BYTES", tot)
for f in sorted(glob.glob("raw/[12][09][09]*")):
    if "_" not in os.path.basename(f): print(f, sorted(os.listdir(f)))
