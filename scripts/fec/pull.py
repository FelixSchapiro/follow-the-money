"""Gradually download Virginia-related FEC itemized records through the OpenFEC API.

Each run works for a time budget, pacing itself to the rate the API actually allows:
it starts at the per-minute limit the API reports in X-RateLimit-Limit, slows down
whenever it gets a 429, and speeds up again after a long run of successes. Progress
(a keyset cursor per stream) is saved in state.json so the next run carries on.

Output: fec/out/<stream>/<run>-<part>.jsonl.gz (flat records) and fec/state.json.
"""
import gzip, json, os, sys, time, threading, urllib.request, urllib.parse, urllib.error

KEY = os.environ.get("FEC_API_KEY") or sys.exit("FEC_API_KEY is not set")
BUDGET = float(os.environ.get("FEC_BUDGET_MINUTES", "50")) * 60
RUN = os.environ.get("GITHUB_RUN_ID", str(int(time.time())))
WORKERS = int(os.environ.get("FEC_WORKERS", "3"))
BASE = os.environ.get("FEC_BASE", "https://api.open.fec.gov/v1")
STATE = "fec/state.json"
OUT = "fec/out"
UA = "follow-the-money/1.0 (personal open-data project)"

def default_streams():
    s = []
    for cy in range(2026, 1978, -2):
        s.append({"id": f"A-VA-{cy}", "endpoint": "schedules/schedule_a",
                  "params": {"contributor_state": "VA", "two_year_transaction_period": cy},
                  "cursor": {}, "done": False, "rows": 0, "pages": 0, "expected": None})
    return s

state = json.load(open(STATE)) if os.path.exists(STATE) else {"streams": default_streams(), "rate": {}, "runs": []}
rate = state.setdefault("rate", {})

# Queue (Felix, Dec 22): finish the Virginia-donor download first, then
#  1) list every federal committee based in Virginia,
#  2) all receipts of those committees (covers donors from other states),
#  3) all spending (Schedule B) of those committees.
# Phase-2 streams wait until every phase-1 stream is done.
if not state.get("phase2_queued"):
    state["streams"].append({"id": "CMTE-VA", "endpoint": "committees", "params": {"state": "VA"}, "phase": 2,
                             "cursor": {}, "done": False, "rows": 0, "pages": 0, "expected": None, "kind": "committee_list"})
    state["phase2_queued"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

# Queue (Felix, Dec 23): totals (raised, spent, cash) for every Virginia federal candidate,
# a few hundred calls, alongside the committee list once the Virginia-donor download is done.
if not state.get("cand_totals_queued"):
    state["streams"].append({"id": "CAND-VA-totals", "group": "CAND-VA-totals", "endpoint": "candidates/totals",
                             "params": {"state": "VA", "per_page": 100, "sort": "-receipts"}, "phase": 2,
                             "cursor": {}, "done": False, "rows": 0, "pages": 0, "expected": None})
    state["cand_totals_queued"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

# Queue (Felix, Dec 23): after all of the above, outside spending (independent expenditures,
# Schedule E) on Virginia races, about 34,000 records. Phase 5, so it waits for phases 1-4.
if not state.get("phase5_queued"):
    state["streams"].append({"id": "E-VAraces", "group": "E-VAraces", "endpoint": "schedules/schedule_e",
                             "params": {"candidate_office_state": "VA"}, "phase": 5,
                             "cursor": {}, "done": False, "rows": 0, "pages": 0, "expected": None})
    state["phase5_queued"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

def add_committee_streams(committees):
    """committees: list of [committee_id, [cycles with financial activity]]."""
    cycles = sorted({c for _, cs in committees for c in cs}, reverse=True)
    new = []
    for cy in cycles:
        for cid, cs in committees:
            if cy in cs:
                new.append({"id": f"A-cmte-{cid}-{cy}", "group": f"A-VAcmte-{cy}", "endpoint": "schedules/schedule_a",
                            "params": {"committee_id": cid, "two_year_transaction_period": cy}, "phase": 3,
                            "cursor": {}, "done": False, "rows": 0, "pages": 0, "expected": None})
    for cy in cycles:
        ids = [cid for cid, cs in committees if cy in cs]
        for i in range(0, len(ids), 10):
            new.append({"id": f"B-cmte-{cy}-{i // 10}", "group": f"B-VAcmte-{cy}", "endpoint": "schedules/schedule_b",
                        "params": {"committee_id": ids[i:i + 10], "two_year_transaction_period": cy}, "phase": 4,
                        "cursor": {}, "done": False, "rows": 0, "pages": 0, "expected": None})
    state["streams"].extend(new)
    print(f"Queued {len(new):,} streams for {len(committees):,} Virginia committees", flush=True)
interval = rate.get("interval", 1.0)          # seconds between calls
streak = 0
stats = {"run": RUN, "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "calls": 0, "rows": 0, "429": 0, "errors": 0}
t_end = time.time() + BUDGET

def flatten(r):
    out = {k: v for k, v in r.items() if not isinstance(v, (dict, list))}
    c = r.get("committee") or {}
    for k in ("state", "party", "committee_type", "committee_type_full", "designation_full", "organization_type_full", "city", "zip"):
        out[f"committee_{k}"] = c.get(k)
    out["committee_candidate_ids"] = ",".join(c.get("candidate_ids") or [])
    return out

lock = threading.Lock()
next_slot = [time.time()]

def wait_turn():
    """Space call starts at least `interval` seconds apart across all workers."""
    with lock:
        now = time.time()
        slot = max(now, next_slot[0])
        next_slot[0] = slot + interval
        stats["calls"] += 1
    time.sleep(max(0, slot - now))

def call(endpoint, params):
    global interval, streak
    q = dict(params, api_key=KEY, per_page=100)
    url = f"{BASE}/{endpoint}/?" + urllib.parse.urlencode(q, doseq=True)
    for attempt in range(8):
        wait_turn()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=120) as resp:
                lim = resp.headers.get("X-RateLimit-Limit")
                rem = resp.headers.get("X-RateLimit-Remaining")
                if lim:
                    rate["reported_limit"] = int(lim)
                if rem is not None:
                    rate["last_remaining"] = int(rem)
                data = json.loads(resp.read())
            with lock:
                streak += 1
                if streak >= 300 and interval > 0.25:
                    interval = max(0.25, interval * 0.95); streak = 0
            return data
        except urllib.error.HTTPError as e:
            if e.code == 429:
                with lock:
                    stats["429"] += 1; streak = 0
                    interval = min(30.0, interval * 1.5)
                    next_slot[0] = time.time() + int(e.headers.get("Retry-After") or 60)
                wait = int(e.headers.get("Retry-After") or 60)
                print(f"429: slowing to {interval:.2f}s per call, waiting {wait}s", flush=True)
                time.sleep(wait)
            elif e.code >= 500:
                stats["errors"] += 1
                time.sleep(min(300, 15 * 2 ** attempt))
            else:
                raise
        except (urllib.error.URLError, TimeoutError) as e:
            stats["errors"] += 1
            time.sleep(min(300, 15 * 2 ** attempt))
        if time.time() > t_end:
            return None
    return None

taken = set()

def next_stream():
    with lock:
        open_phases = [st.get("phase", 1) for st in state["streams"] if not st["done"]]
        if not open_phases:
            return None
        current = min(open_phases)   # never start a later phase while an earlier one is unfinished
        for st in state["streams"]:
            if not st["done"] and st["id"] not in taken and st.get("phase", 1) == current:
                taken.add(st["id"]); return st
    return None

def worker(n):
    # One output file per worker per group per run, so a release never collects
    # more than a few files an hour even when streams are small (one committee each).
    handles, counts = {}, {}
    def out(folder):
        if folder not in handles:
            os.makedirs(f"{OUT}/{folder}", exist_ok=True)
            path = f"{OUT}/{folder}/{RUN}-{n}.jsonl.gz"
            handles[folder] = (gzip.open(path, "wt", encoding="utf-8"), path); counts[folder] = 0
        return handles[folder][0]
    while time.time() < t_end:
        s = next_stream()
        if s is None:
            break
        folder = s.get("group", s["id"])
        fh = out(folder)
        found = []
        written = 0
        while time.time() < t_end:
            data = call(s["endpoint"], {**s["params"], **s["cursor"]})
            if data is None:
                break
            res = data.get("results") or []
            pag = data.get("pagination") or {}
            for r in res:
                fh.write(json.dumps(flatten(r), separators=(",", ":")) + "\n")
                if s.get("kind") == "committee_list":
                    found.append([r["committee_id"], sorted(set(r.get("cycles_has_financial") or r.get("cycles") or []))])
            with lock:
                if s["expected"] is None:
                    s["expected"] = pag.get("count")
                written += len(res); s["rows"] += len(res); s["pages"] += 1; stats["rows"] += len(res)
                last = pag.get("last_indexes")
                page, pages = pag.get("page"), pag.get("pages")
                if res and last:
                    s["cursor"] = {k: v for k, v in last.items() if v is not None}
                elif res and not last and page and pages and page < pages:
                    s["cursor"] = {"page": page + 1}      # page-numbered endpoints (committee list)
                else:
                    s["done"] = True
                    print(f"{s['id']}: finished, {s['rows']:,} rows", flush=True)
                if s.get("kind") == "committee_list":
                    state.setdefault("va_committees", []).extend(found); found = []
                    if s["done"]:
                        add_committee_streams(state["va_committees"])
                if s["pages"] % 500 == 0:
                    print(f"{s['id']}: {s['rows']:,} of ~{s['expected'] or 0:,} rows; {interval:.2f}s between calls", flush=True)
            if s["done"]:
                break
        counts[folder] += written
    for folder, (fh, path) in handles.items():
        fh.close()
        if counts[folder] == 0:
            os.remove(path)

threads = [threading.Thread(target=worker, args=(i,)) for i in range(WORKERS)]
for th in threads: th.start()
for th in threads: th.join()

elapsed = BUDGET - max(0, t_end - time.time())
stats["finished"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
stats["calls_per_hour"] = round(stats["calls"] / max(1, elapsed) * 3600)
rate["interval"] = round(interval, 3)
state["runs"] = (state.get("runs") or [])[-200:] + [stats]
json.dump(state, open(STATE, "w"), indent=1)
done = sum(x["rows"] for x in state["streams"]); exp = sum(x["expected"] or 0 for x in state["streams"])
print(json.dumps(stats), f"total {done:,} rows so far; known total ~{exp:,}", flush=True)
