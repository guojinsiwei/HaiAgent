"""Read-only, one-shot status of the 150 formal slots. Run with python3 -B."""
from collections import Counter, defaultdict
from pathlib import Path
import hashlib
import json
import os
import time

M = Path(__file__).resolve().parent
B = M.parent
PLAN = "2d5271c245ab379230e483e28c6fe1746a187f5b4160164d1a88fef446b038f5"
ARMS = ("delta_v4", "high", "rb")


def read(path):
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        return {}


def rows(path, stats, needle=None):
    if path.is_file():
        with path.open("rb") as stream:
            for line in stream:
                if needle and needle not in line:
                    continue
                try:
                    yield json.loads(line)
                except (ValueError, UnicodeError):
                    stats["partial"] += 1


def stamp(path):
    try:
        return path.stat().st_mtime
    except FileNotFoundError:
        return 0


def describe(path):
    obj = read(path)
    if not obj:
        return "absent"
    if obj.get("plan") != PLAN:
        raise RuntimeError("plan mismatch in " + path.name)
    pid = obj.get("pid")
    alive = isinstance(pid, int) and Path("/proc", str(pid)).exists()
    return "%s pid=%s/%s age=%ds" % (obj.get("phase"), pid, "live" if alive else "gone",
                                       max(0, time.time() - stamp(path)))


def locks():
    try:
        table = {}
        for row in Path("/proc/locks").read_text().splitlines():
            fields = row.split()
            if len(fields) < 6 or fields[1] != "FLOCK":
                continue
            major, minor, ino = fields[5].split(":")
            table[int(major, 16), int(minor, 16), int(ino)] = fields[4]
        result = []
        for p in (B / "campaign.lock", M / "maintenance.lock"):
            if p.exists():
                st = p.stat()
                key = (os.major(st.st_dev), os.minor(st.st_dev), st.st_ino)
                result.append(p.stem + "=" + table.get(key, "free"))
        return ",".join(result) or "none"
    except (OSError, ValueError):
        return "unknown"


def meter(d, arm, stats, models, live, fixes):
    # Request terminal rows repeat all the metadata from their corresponding starts.
    final = {}
    for row in rows(d / "physical.jsonl", stats):
        final[row["uid"]] = row
    for row in final.values():
        event = row["event"]
        route = row.get("route") or {}
        if row.get("plan") != PLAN or row.get("arm") != arm:
            stats["wrong_slot"] += 1
        if (event != "error" or row.get("posted")) and (
            route.get("peer") != "offline-peer-8.invalid" or route.get("fallback") is not False
            or row.get("endpoint") != "https://api.deepseek.com/v1/chat/completions"
            or row.get("provider") != "DeepSeek" or row.get("requested") != "deepseek-flash"
        ):
            stats["route_model_alert"] += 1
        if event == "start":
            stats["inflight" if live else "unresolved"] += 1
            continue
        stats[event] += 1
        fix = fixes.get(row.get("uid"))
        if fix and row.get("unknown") and row.get("request_id")==fix['request_id'] and row.get("error")=="usage":
            row = dict(row, unknown=False, tokens=fix['known_tokens'])
            stats["reconciled_zero"] += 1
        if isinstance(row.get("tokens"), int):
            stats["tokens"] += row["tokens"]
        elif row.get("posted") or event == "ok":
            stats["missing"] += 1
        if row.get("unknown"):
            stats["unknown"] += 1
        if event == "ok" or row.get("posted"):
            identity = (row.get("provider"), row.get("requested"), row.get("returned"),
                        row.get("version") or row.get("snapshot") or "undisclosed",
                        row.get("fingerprint"), route.get("peer"))
            models[identity][arm] += 1
    stats["compact_retry"] += sum(r.get("event") == "compaction_feedback" for r in
                             rows(d / "audit/host-ledger.jsonl", stats, b"compaction_feedback"))
    stats["feedback"] += sum(r.get("event") == "decision_feedback" for r in
                             rows(d / "audit/host-ledger.jsonl", stats, b"decision_feedback"))


def main():
    plan = read(B / "design.json")
    state = read(B / "state.json")
    if plan.get("id") != PLAN or state.get("plan") != PLAN:
        raise RuntimeError("missing or unrelated design/state")
    fixes={f['uid']:f for item in read(M / "active.json").get("restart",[]) if (f:=item.get("reconciliation"))}
    jobs = [tuple(j) for j in plan["jobs"]]
    pairs = {(p["id"], n) for p in plan["points"] for n in range(10)}
    if len(jobs) != 150 or set(jobs) != {(*x, a) for x in pairs for a in ARMS}:
        raise RuntimeError("unexpected jobs")
    active = {tuple(j) for j in state.get("active", [])}
    flags = [str((r / f).relative_to(B.parent)) for r in (B.parent, B, M)
             for f in ("HOLD", "STOP", "DRAIN", "USER-STOP", "PAID_START_HOLD") if (r / f).exists()]
    print("supervisor", describe(M / "heartbeat.json"), "takeover", (M / "active.json").exists(),
          "locks", locks(), "flags", flags or "-")
    print("dispatcher", describe(B / "state.json"), "active", len(active), "pending", state.get("pending"),
          "bound_CNY", state.get("accounted_bound_cny"), "/", state.get("limit_cny"))
    totals, models = defaultdict(Counter), defaultdict(Counter)
    scored, alerts = {}, []
    for job in jobs:
        point, n, arm = job
        stats = totals[arm]
        ds = sorted((B / "runs" / point / str(n) / arm).glob("attempt-*"))
        label = "%s/%s/%s" % job
        if not ds:
            stats["launch" if job in active else "waiting"] += 1
            continue
        if len(ds) > 1:
            stats["retried"] += 1
        for d in ds:
            g = read(d / "official.json")
            if g:
                sol = read(d / "solved.json")
                patch = d / "workspace.diff"
                if (job in scored or g.get("plan") != PLAN or g.get("score") not in (0, 1)
                        or (g.get("point"), g.get("repeat"), g.get("arm")) != job
                        or not patch.is_file() or sol.get("turns", 201) > 200
                        or not g.get("patch_sha256") == sol.get("patch_sha") ==
                        hashlib.sha256(patch.read_bytes()).hexdigest()):
                    alerts.append(label + ":bad_or_duplicate_grade")
                else:
                    scored[job] = g["score"]
                    if d != ds[0]:
                        stats["retry_scored"] += 1
                        stats["retry_pass"] += g["score"]
                    if d != ds[-1]:
                        alerts.append(label + ":attempt_after_grade")
            meter(d, arm, stats, models, d == ds[-1] and job in active and not g, fixes)
        d = ds[-1]
        if job in scored:
            continue
        grading = (d / "solved.json").exists()
        failure = next((p for p in ("assessment-error", "interruption") if (d / (p + ".json")).exists()), None)
        if failure:
            stats["failed"] += 1
            alerts.append(label + ":" + failure)
        elif job not in active:
            stats["unassigned"] += 1
            alerts.append(label + ":not_active")
        else:
            stats["grading" if grading else "working"] += 1
            newest = max(stamp(d / p) for p in (".", "physical.jsonl", "audit/host-ledger.jsonl",
                                                  "audit/device/tools.jsonl", "solved.json"))
            age = int(time.time() - newest)
            if age > (6300 if grading else 600):
                alerts.append(label + ":stale?%ds" % age)
    common = [x for x in pairs if all((*x, a) in scored for a in ARMS)]
    print("formal scored", len(scored), "/150; tokens include all formal attempts; paired slots", len(common))
    for arm in ARMS:
        s = totals[arm]
        vals = [v for j, v in scored.items() if j[2] == arm]
        print(arm, "pass/scored=%d/%d paired=%d/%d retry_pass/scored/slots=%d/%d/%d" % (
            sum(vals), len(vals), sum(scored[(*x, arm)] for x in common), len(common),
            s["retry_pass"], s["retry_scored"], s["retried"]),
              " ".join("%s=%d" % (k, s[k]) for k in ("working", "grading", "failed", "tokens", "missing",
                       "ok", "error", "inflight", "feedback", "compact_retry", "reconciled_zero", "unknown", "unresolved", "unassigned", "launch",
                       "waiting", "partial", "wrong_slot", "route_model_alert") if s[k] or k in ("missing", "tokens", "feedback")))
    for key, counts in sorted(models.items(), key=lambda item: -sum(item[1].values()))[:10]:
        print("provider/request/return/version/fp/peer", *key, dict(counts))
    if len(models) > 10:
        print("more model/route combinations", len(models) - 10)
    print("alerts", len(alerts), *alerts[:12])


if __name__ == "__main__":
    main()
