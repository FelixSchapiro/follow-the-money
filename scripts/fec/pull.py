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
BASE = "https://api.open.fec.gov/v1"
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
    url = f"{BASE}/{endpoint}/?" + urllib.parse.urlencode(q)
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
        for st in state["streams"]:
            if not st["done"] and st["id"] not in taken:
                taken.add(st["id"]); return st
    return None

def worker(n):
    part = 0
    while time.time() < t_end:
        s = next_stream()
        if s is None:
            return
        os.makedirs(f"{OUT}/{s['id']}", exist_ok=True)
        path = f"{OUT}/{s['id']}/{RUN}-{n}-{part}.jsonl.gz"; part += 1
        fh = gzip.open(path, "wt", encoding="utf-8")
        written = 0
        while time.time() < t_end:
            data = call(s["endpoint"], {**s["params"], **s["cursor"]})
            if data is None:
                break
            res = data.get("results") or []
            pag = data.get("pagination") or {}
            for r in res:
                fh.write(json.dumps(flatten(r), separators=(",", ":")) + "\n")
            with lock:
                if s["expected"] is None:
                    s["expected"] = pag.get("count")
                written += len(res); s["rows"] += len(res); s["pages"] += 1; stats["rows"] += len(res)
                last = pag.get("last_indexes")
                if not res or not last:
                    s["done"] = True
                    print(f"{s['id']}: finished, {s['rows']:,} rows", flush=True)
                else:
                    s["cursor"] = {k: v for k, v in last.items() if v is not None}
                if s["pages"] % 500 == 0:
                    print(f"{s['id']}: {s['rows']:,} of ~{s['expected'] or 0:,} rows; {interval:.2f}s between calls", flush=True)
            if s["done"]:
                break
        fh.close()
        if written == 0:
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
