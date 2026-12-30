# Read-only. Count final graded attempts separately from all formal API spend.
$script = @'
cd /EXAMPLE_WORKSPACE/motivation-classics-20261220/dsh-rs12-rb08-official-20261224 || exit 2
date -Is
python3 -B - <<'PY'
import hashlib, json
from collections import Counter, defaultdict
from pathlib import Path

NEW = Path(".")
OLD = Path("../dsh-v4-rs200-official-20261223-r2")
DELTA_PLAN = "2d5271c245ab379230e483e28c6fe1746a187f5b4160164d1a88fef446b038f5"
TEMPS = {"delta_v4": 1.2, "high": 1.2, "rb": 0.8}
SOLVER = {"agent", "solver", "main", "chat", "default", "completion"}

def read(path):
    return json.loads(path.read_bytes()) if path.is_file() else {}

def lines(path, stats, needle=None):
    if path.is_file():
        with path.open("rb") as f:
            for line in f:
                if needle and needle not in line:
                    continue
                try:
                    yield json.loads(line)
                except ValueError:
                    stats["partial_lines"] += 1

def status(root):
    state = read(root / "state.json")
    pid = state.get("pid")
    print(root.name or Path.cwd().name, state.get("phase", "no snapshot"), state.get("at"),
          "pid", pid, "alive", bool(pid and Path("/proc", str(pid)).exists()),
          "active", len(state.get("active", [])), "pending", state.get("pending"),
          "scored", state.get("scored"), "failed", state.get("failed"))
    flags = [str(p / name) for p in (Path(".."), root, root / "maintenance")
             for name in ("HOLD","DRAIN","STOP","USER-STOP","PAID_START_HOLD") if (p / name).exists()]
    if flags:
        print("markers", flags)
    return state

state = status(NEW)
validation = read(NEW / "validation.json")
if validation:
    print("validation (excluded)", validation.get("passed"), "calls", validation.get("calls"))
if not state:
    raise SystemExit(0)
plans = {r: read(r / "design.json") for r in (NEW, OLD)}
if not plans[NEW]:
    status(OLD)
    print("new batch before admission, preflight evidence", len(list((NEW/"validation").glob("**/receipt.json"))))
    raise SystemExit(0)
assert plans[NEW]["id"] == state["plan"] == 'c3966db40944b5df2a213d877891ff928c7c10683796b2530e670a6d94583ec2'
assert plans[OLD]["id"] == DELTA_PLAN
arms = {NEW: ("high","rb"), OLD: ("delta_v4",)}
points = {r: {p["id"]: p for p in plans[r]["points"]} for r in plans}
assert len(points[NEW]) == 5 and points[NEW].keys() == points[OLD].keys()
for pt, p in points[NEW].items():
    assert all(p[k] == points[OLD][pt][k] for k in
               ("task","cut","image","tmp","git","history_hash","prefix_hash","patch")), pt
slots = {(pt,n) for pt in points[NEW] for n in range(10)}
scores, stats, models = defaultdict(dict), defaultdict(Counter), defaultdict(Counter)
alerts = []

def inspect_calls(d, root, job, task, live, fixes):
    arm = job[-1]
    s = stats[arm]
    # One start and one terminal event share a request UID. Never bill a start twice.
    rows = {r["uid"]: r for r in lines(d / "physical.jsonl", s)}
    work = read(d / "job.json")
    out = Counter()
    for uid, r in rows.items():
        assert (r["plan"], r["task"], r["trial"], r["arm"], r["phase"]) == (
            plans[root]["id"], task, work["id"], arm, "formal"), d
        role = "solver" if r["role"] in SOLVER else "aux"
        temp = TEMPS[arm] if role == "solver" else 0.3
        event = r["event"]
        route = r.get("route") or {}
        if (r.get("temperature") != temp or r.get("provider") != "DeepSeek"
                or r.get("requested") != "deepseek-flash" or not r.get("stream")
                or r.get("thinking") != "disabled"
                or r.get("endpoint") != "https://api.deepseek.com/v1/chat/completions"
                or ((r.get("posted") or event == "start") and
                    (route.get("peer") != "offline-peer-8.invalid" or route.get("fallback") is not False))):
            out["config_alerts"] += 1
        if event == "start":
            out["inflight" if live else "unclosed"] += 1
            continue
        out[event] += 1
        if not r.get("posted") and event != "ok":
            continue
        key = (r["provider"], r["requested"], r.get("returned") or "missing",
               r.get("version") or r.get("snapshot") or "undisclosed",
               r.get("fingerprint") or "missing", route.get("peer"), role, r.get("temperature"))
        models[arm][key] += 1
        tokens = r.get("tokens")
        if tokens is None and uid in fixes:
            fix = fixes[uid]
            assert fix["request_id"] == r["request_id"] and fix["known_tokens"] == r["usage"]["total_tokens"]
            tokens = fix["known_tokens"]
            out["reconciled"] += 1
        if type(tokens) is int and tokens >= 0:
            out["tokens"] += tokens
        else:
            out["missing"] += 1
    out["feedback"] = sum(e.get("event") == "decision_feedback"
                          for e in lines(d / "audit/host-ledger.jsonl", s, b"decision_feedback"))
    if not rows and (d / "official.json").exists():
        out["missing_ledger"] += 1
    s.update(out)
    return out

for root, selected in arms.items():
    p = plans[root]
    snapshot = state if root == NEW else read(root / "state.json")
    assert snapshot["plan"] == p["id"]
    active = {tuple(j) for j in snapshot.get("active", [])}
    roster = [tuple(j) for j in p["jobs"] if j[-1] in selected]
    assert len(roster) == 50 * len(selected) and set(roster) == {(*k,a) for k in slots for a in selected}
    assert root != NEW or len(p["jobs"]) == 100
    assert p["turns"] == 200 and p["repeats"] == 10 and p["auxiliary_temperature"] == 0.3
    assert all(p["temperature"][a] == TEMPS[a] for a in selected)
    fixes = {}
    for item in read(root / "maintenance/active.json").get("restart", []):
        fix = item.get("reconciliation")
        if fix:
            fixes[fix["uid"]] = fix
    print("plan", p["id"], "included", selected)
    for job in roster:
        pt, n, a = job
        s, point = stats[a], points[root][pt]
        ds = sorted((root / "runs" / pt / str(n) / a).glob("attempt-*"))
        if not ds:
            s["launching" if job in active else "pending"] += 1
            continue
        s["retry_slots"] += int(len(ds) > 1)
        for d in ds:
            assert not d.is_symlink() and d.is_dir()
            grade = read(d / "official.json")
            usage = inspect_calls(d, root, job, point["task"], job in active and d == ds[-1] and not grade, fixes)
            if d != ds[-1]:
                assert not grade, "attempt after grade: " + str(d)
                s["superseded_tokens"] += usage["tokens"]
                continue
            if grade:
                sol = read(d / "solved.json")
                assert all((v["point"], v["repeat"], v["arm"]) == job and v["plan"] == p["id"]
                           for v in (sol, grade)), d
                assert not sol["offline"] and sol["turns"] <= 200 and grade["score"] in (0,1)
                assert grade["patch_sha256"] == sol["patch_sha"] == hashlib.sha256((d/"workspace.diff").read_bytes()).hexdigest()
                assert all(sol[k] == point[t] for k,t in (("base_patch","patch"),("history","history_hash"),
                           ("image","image"),("git","git"),("tmp","tmp"))), d
                ident = read(d/"audit/device/identity.json")
                assert ident["observations"] == sol["observations"] and ident["solverTemperature"] == TEMPS[a]
                assert ident.get("source") == (p["v4"] if a == "delta_v4" else None)
                assert ident["memory"] == (p["memory"][point["task"]]["sha"] if a == "rb" else None)
                scores[a][pt,n] = (grade["score"], usage, sol["observations"])
            elif (d/"interruption.json").exists() or (d/"assessment-error.json").exists():
                s["failed"] += 1
                alerts.append(str(d))
            else:
                s["grading" if (d/"solved.json").exists() else "working" if job in active else "unassigned"] += 1

def report(title, keys, selected):
    assert all(len({scores[a][k][2] for a in selected}) == 1 for k in keys), "different fork observations"
    wins = {k for k in keys if all(scores[a][k][0] == 1 for a in selected)}
    print(title, "slots", len(keys), "all_pass", len(wins))
    for a in selected:
        def total(field, group=keys):
            return sum(scores[a][k][1][field] for k in group)
        print(" ", a, "pass", sum(scores[a][k][0] for k in keys), "known_tokens", total("tokens"),
              "all_pass_tokens", total("tokens", wins), "missing_usage", total("missing"),
              "missing_ledgers", total("missing_ledger"), "unclosed", total("unclosed"), "feedback", total("feedback"))

print("Formal grades only. Token columns below use the graded attempt only.")
for a in TEMPS:
    report("scored", set(scores[a]), [a])
for selected in (("delta_v4","high"), ("delta_v4","rb"), tuple(TEMPS)):
    report("paired " + "+".join(selected), set.intersection(*(set(scores[a]) for a in selected)), selected)
print("Formal usage including all retries and in-progress attempts. No probes or validation.")
for a in TEMPS:
    s = stats[a]
    print(a, " ".join("%s=%d" % (k, s[k]) for k in (
        "tokens","missing","feedback","ok","error","inflight","retry_slots","superseded_tokens","reconciled",
        "unclosed","missing_ledger","partial_lines","config_alerts","working","grading","launching","pending",
        "failed","unassigned") if s[k] or k in ("tokens","missing","feedback")))
    for key, count in models[a].most_common():
        print(" ", count, "provider/request/return/version/fp/peer/role/temp", *key)
print("failed slots", len(alerts), *alerts[:10])
PY
exit $? # trailing PowerShell line ending
'@
$script.Replace("`r","") | ssh -o BatchMode=yes -o ConnectTimeout=12 -o StrictHostKeyChecking=yes research-host.invalid 'bash -s'
if ($LASTEXITCODE -ne 0) { throw 'Status failed' }
