"""Nebraska Accountability and Disclosure Commission (TRACER) yearly extracts, 2021 on (the start of its current system).
See tracer_extract.py."""
ST, STNAME, ABBR = "ne", "Nebraska", "NE"
R = dict(id="Receipt ID", org="Org ID", type="Receipt Transaction/Contribution Type", type2="Other Funds Type", date="Receipt Date",
         amt="Receipt Amount", ptype="Contributor or Transaction Source Type", last="Contributor or Source Name (Individual Last Name)",
         cname="Filer Name", ctype="Filer Type", cand="Candidate Name")
E = dict(id="Expenditure ID", org="Org ID", type="Expenditure Transaction Type", type2="Expenditure Sub Type", date="Expenditure Date",
         amt="Expenditure Amount", ptype="Payee or Recipient or In-Kind Contributor Type", last="Payee or Recipient or In-Kind Contributor Name",
         cname="Filer Name", ctype="Filer Type", cand="Candidate Name", so="Support Or Oppose", target="Candidate Name or Ballot Issue")
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "states", "tracer_extract.py")).read())
