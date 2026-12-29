echo "== NY contributions sample"; curl -sS -m 60 "https://data.ny.gov/resource/4j2b-6a2j.json?\$limit=2&\$order=:id" | python3 -m json.tool | head -80
echo "== NY counts"; for id in e9ss-239a 4j2b-6a2j ajsb-8pni; do curl -sS -m 60 "https://data.ny.gov/resource/$id.json?\$select=count(*)"; echo " $id"; done
echo "== NY expenditures sample"; curl -sS -m 60 "https://data.ny.gov/resource/ajsb-8pni.json?\$limit=1" | python3 -m json.tool | head -60
echo "== NY dataset license"; curl -sS -m 60 "https://data.ny.gov/api/views/4j2b-6a2j.json" | python3 -c "import json,sys;d=json.load(sys.stdin);print(d.get('license'),d.get('attribution'),d.get('rowsUpdatedAt'));print((d.get('description') or '')[:900])"
echo "== FollowTheMoney API"; curl -sS -m 30 -L "https://api.followthemoney.org/?mode=json" | head -c 800; echo
