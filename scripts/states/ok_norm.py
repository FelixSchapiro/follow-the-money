"""Oklahoma Ethics Commission (Guardian, TRACER) yearly extracts, 2015 on. See tracer_extract.py."""
ST, STNAME, ABBR = "ok", "Oklahoma", "OK"
R = dict(id="Receipt ID", org="Org ID", type="Receipt Type", date="Receipt Date", amt="Receipt Amount", ptype="Receipt Source Type",
         last="Last Name", cname="Committee Name", ctype="Committee Type", cand="Candidate Name")
E = dict(id="Expenditure ID", org="Org ID", type="Expenditure Type", date="Expenditure Date", amt="Expenditure Amount", ptype=None,
         last="Last Name", cname="Committee Name", ctype="Committee Type", cand="Candidate Name", purpose="Purpose")
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "states", "tracer_extract.py")).read())
