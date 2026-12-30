"""Ten native first decisions, never executed or counted as study rollouts."""
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pinned import B, ARMS, now, read, save, sha, serial, require
from settings200 import CFG, TEMPS
from preflight import gate, host
import decision_feedback as feedback

V = B / "validation"
PROOF = B / "validation.json"


def _inputs(plan, live=False):
    smoke = read(B / "offline-check.json")
    root = Path(smoke["root"])
    points = plan["points"]
    require(TEMPS == plan["temperature"] == {"high": 1.2, "rb": .8} and plan["cfg"] == CFG
            and set(ARMS) == set(TEMPS) and len(ARMS) == 2
            and len(points) == len({p["id"] for p in points}) == len({p["task"] for p in points}) == 5
            and root.resolve().parent == (B / "offline" / plan["id"]).resolve()
            and smoke["verified"] == plan["id"] and smoke["paid"] == 0 and len(smoke["checks"]) == 5,
            "wrong two-arm replay")
    jobs = []
    for p, check in zip(points, smoke["checks"]):
        task, point = p["task"], p["id"]
        require(check["task"] == task and check["point"] == point and check["arms"] == list(ARMS)
                and check["observations"], "wrong smoke point")
        for arm in ARMS:
            d = root / point / arm
            sol, meter = read(d/"solved.json"), read(d/"meter.json")
            ident = read(d/"audit/device/identity.json")
            initial = read(d/"audit/device/initial-input.json")
            first = next(r for r in host.lines(d/"audit/host-ledger.jsonl")
                         if r["event"] == "request" and r["role"] in gate.SOLVER)
            require(sol["plan"] == ident["experiment"] == first["plan"] == plan["id"]
                    and sol["point"] == ident["point"] == point
                    and sol["arm"] == ident["arm"] == first["arm"] == arm
                    and sol["task"] == ident["task"] == first["task"] == task
                    and sol["observations"] == ident["observations"] == check["observations"]
                    and ident["prefix"] == p["prefix_hash"] and sol["patch_sha"] == p["patch"]
                    and sol["offline"] and meter["offline"] and not meter["failed"] and meter["physical"] == 0
                    and not (d/"physical.jsonl").exists() and sol["tools"] >= 1
                    and first["offline"] and first["step"] == 0 and first["temperature"] == ident["solverTemperature"] == TEMPS[arm]
                    and ident["samples"] == 1 and initial["goal"] and initial["transcript"] == 1
                    and initial["memory"] == int(arm == "rb") and initial["tools"] == first["tools"]
                    and "bash" in first["tools"] and not any(t.startswith("kz_") for t in first["tools"]),
                    "unproven native offline input")
            if live:
                msg = gate.validation_inputs[task, arm]
                require(msg["max_tokens"] == 16384 and len(serial(msg)) == first["chars"]
                        and msg["messages"] and len(msg["messages"]) == first["messages"]
                        and [t["function"]["name"] for t in msg["tools"]] == first["tools"], "input drift")
            jobs.append(dict(id=sha(serial([plan["id"], "validation", point, arm])), point=point,
                             task=task, arm=arm, phase="canary", experiment=plan["id"], wall=720,
                             tools=first["tools"], role=first["role"], observations=check["observations"]))
    if live:
        require(len(gate.validation_inputs) == len(jobs) == 10, "extraneous first decisions")
    return jobs


def _dir(job):
    return V / job["point"] / job["arm"]


def _check(job):
    d = _dir(job)
    proof = read(d/"receipt.json")
    rows = host.lines(d/"physical.jsonl")
    history = host.lines(d/"audit/host-ledger.jsonl")
    requests = [e for e in history if e["event"] == "request"]
    fixes = [e["from_uid"] for e in history if e["event"] == "decision_feedback"]
    n, t = len(requests), TEMPS[job["arm"]]
    require(1 <= n <= 3 and len(rows) == 2*n and proof["physical"] == n and proof["job"] == job
            and len({r["body_sha"] for r in rows}) == n and proof["initial"] == requests[0]["initial_sha"]
            and fixes == [r["uid"] for r in rows[1:-1:2]], "invalid validation chain")
    terminal = rows[1::2]
    route = gate.client.route
    for step, (req, start, r) in enumerate(zip(requests, rows[::2], terminal)):
        require(start["event"] == "start" and not start["posted"] and start["uid"] == r["uid"]
                and start["body_sha"] == r["body_sha"] and r["physical"] == step+1 and r["attempt"] == 1
                and r["plan"] == job["experiment"] and r["trial"] == job["id"] and r["task"] == job["task"]
                and r["arm"] == job["arm"] and r["role"] == job["role"] and r["phase"] == job["phase"]
                and r["initial_sha"] == req["initial_sha"] and req["tools"] == job["tools"]
                and r["step"] == req["step"] == step and r["recovery"] == (step != 0)
                and r["logical"] == req["logical"] == (10**12 + step if step else 1), "request identity drift")
        require(r["posted"] and r["http"] == 200 and r["done"] and r["stream"] and r["mode"] == "sse"
                and r["route"]["peer"] == route.PIN and r["route"]["fallback"] is False
                and len(r["route"]["origins"]) == 2 and r["endpoint"] == route.ENDPOINT
                and r["provider"] == "DeepSeek" and r["group"] == CFG["group"]
                and r["requested"] == CFG["model"] and r["returned"] in (CFG["model"], "deepseek-v4.1-flash-1214")
                and r["completion_id"] and all(k in r for k in ("version","snapshot","fingerprint","request_id"))
                and r["temperature"] == req["temperature"] == t
                and (r.get("echo") is None or abs(float(r["echo"])-t) <= .0001)
                and r["max_tokens"] == 16384 and r["thinking"] == "disabled" and not r["reasoning_bytes"]
                and not r.get("reasoning_present") and r["unknown"] is False, "unverified delivery")
        bill = r.copy()
        if r.get("explicit_zero"):
            feedback._zero(gate.client, bill)
        else:
            gate.client.account(bill)
        require(bill["charge"] == r["charge"] and bill["tokens"] == r["tokens"]
                and r["usage"]["completion_tokens"] <= 16384, "usage mismatch")
        if step < n-1:
            require(r["error"] in feedback._ERRORS, "unexpected retry")
            feedback._verify(gate, r, job, dict(role=job["role"], max_tokens=16384))
    last = terminal[-1]
    require(last["event"] == "ok" and last["reply_sha"] == proof["reply"]
            and last["finish_reason"] in ("stop", "tool_calls")
            and set(last["toolnames"]) <= set(job["tools"]) and (last["toolnames"] or proof["text"])
            and proof["tokens"] == sum(r["tokens"] for r in terminal)
            and proof["spent"] == sum(r["charge"] for r in terminal), "invalid first response")
    return terminal


def _one(job):
    d = _dir(job)
    audit = d/"audit"
    audit.mkdir(parents=True, exist_ok=False)
    msg = gate.validation_inputs[job["task"], job["arm"]]
    state = gate._state(job["wall"])
    save(audit/"solver-start.json", dict(monotonic=time.monotonic(), at=now()))
    try:
        response = gate._respond(job, audit, False, state, dict(msg, role=job["role"], number=1))
        require(state["count"] == state["decisions"] == len(state["seen"]) and response["model"] == CFG["model"]
                and (response["calls"] or response["content"].strip()), "invalid native first decision")
        save(d/"receipt.json", dict(job=job, initial=sha(serial(msg)), reply=sha(serial(response)),
             text=bool(response["content"].strip()), physical=state["count"], tokens=state["tokens"], spent=state["spent"]))
        _check(job)
        print(now(), "validated", job["point"], job["arm"], state["count"], flush=True)
    except Exception:
        gate._halt("validation failed: " + job["id"])
        raise


def _summary(plan):
    jobs = _inputs(plan)
    rows = [r for job in jobs for r in _check(job)]
    require(len({r["uid"] for r in rows}) == len(rows), "duplicate request")
    files = [B/"offline-check.json"] + [_dir(j)/f for j in jobs for f in
             ("physical.jsonl", "audit/host-ledger.jsonl", "receipt.json")]
    return dict(plan=plan["id"], passed=True, calls=len(jobs), physical=len(rows), executed_tools=0,
                tokens=sum(r["tokens"] for r in rows), charge_cny=sum(r["charge"] for r in rows),
                hashes={str(f.relative_to(B)): sha(f.read_bytes()) for f in files},
                versions=[{k:r.get(k) for k in ("uid","task","arm","requested","returned","version",
                          "snapshot","fingerprint","temperature","echo","request_id","event")} for r in rows])


def verify(plan):
    """Verify an existing receipt in a fresh process, with no transport or key access."""
    proof = read(PROOF)
    require(all(proof[k] == v for k, v in _summary(plan).items()), "validation proof changed")
    return proof


def validate(plan):
    """Run once under the experiment locks. Never replay a partial or failed batch."""
    if PROOF.exists():
        return verify(plan)
    require(gate._plan == plan and not gate.held() and not (B/"runs").exists()
            and getattr(gate, "_feedback_handlers", None) == (gate._call, gate._respond_one),
            "validation not admitted")
    jobs = _inputs(plan, live=True)
    V.mkdir(mode=0o700, exist_ok=False)
    original = gate._call

    def bounded(folder, state, meta, msg):
        require(state["count"] < 3 and state["count"] == meta["step"] and meta["attempt"] == 1
                and meta["phase"] == "canary" and meta["role"] in gate.SOLVER, "validation request cap")
        return original(folder, state, meta, msg)

    gate._call = bounded
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(_one, jobs))
        require(not gate.held(), "validation held")
        proof = dict(_summary(plan), at=now(), accounted_bound_cny=gate.spent())
        save(PROOF, proof)
        return verify(plan)
    except Exception:
        gate._halt("validation failed")
        raise
    finally:
        gate._call = original
