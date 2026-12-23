"""Sample unexecuted proposals without feedback, using frozen on-wire histories."""
import json
import math
import os
import secrets
import time
from contextlib import contextmanager

from solver import temperature
from wire import ROOT, CHAT, Budget, Fault, cap_cost, envelope, now, read, save, serial, sha

ARMS = ("fixed", "ead", "rb")


def _require(condition, reason):
    if not condition:
        raise Fault(reason)


@contextmanager
def _exclusive(folder):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (folder / "probe.lock").open("a+b") as fd:
        if os.name == "nt":
            import msvcrt
            fd.seek(0)
            msvcrt.locking(fd.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def _ledger(folder):
    journal = folder / "calls.jsonl"
    last = {}
    if journal.exists():
        for line in journal.read_bytes().splitlines():
            row = json.loads(line)
            last[row["uid"]] = row
    fees = [r["charge"] if "charge" in r else r["reserve"] for r in last.values()]
    _require(all(math.isfinite(v) and v >= 0 for v in fees), "invalid charge")
    return list(last.values()), math.fsum(fees)


def _body(ctx, cfg, temp, limit):
    return dict(envelope(ctx, cfg["model"], temp, limit, cfg["path"]), **cfg.get("extra", {}))


def _exchange(folder, row, task, arm, index, cfg, limit, role):
    temp = temperature(arm, index)
    _require(row["task"] == task and row["arm"] == arm and row["step"] == index
             and row["role"] == role and row["temperature"] == temp, "request identity mismatch")
    data = read(folder / "exchanges" / (row["uid"] + ".json"))
    body = data["body"]
    ctx = body["messages"]
    if cfg["path"] != CHAT:
        ctx = [{"role":"system", "content":body["system"]}] + ctx
    _require(data["uid"] == row["uid"] and sha(data["text"].encode()) == row["response_sha"]
             and sha(serial(body)) == row["body_sha"] and body == _body(ctx, cfg, temp, limit),
             "exchange provenance mismatch")
    return ctx, dict(uid=row["uid"], response=data["text"], response_sha=row["response_sha"],
                     body_sha=row["body_sha"], reused=role == "solver",
                     exchange=str(folder.relative_to(ROOT) / "exchanges" / (row["uid"] + ".json")))


def _primary(task, plan, folders):
    original, charges = {}, []
    for arm in ARMS:
        active = folders[arm]
        record = read(active / "solved.json")
        _require(record["task"] == task and record["arm"] == arm and record["plan"] == plan["id"],
                 "main run mismatch")
        for attempt in active.parent.glob("attempt-*"):
            rows, fee = _ledger(attempt)
            if attempt == active:
                fee = max(fee, record["cost_estimate"])
                main = rows
            charges.append(fee)
        for index in ([0, 5] if arm == "fixed" else [0]):
            rows = [r for r in main if r["event"] == "ok" and r["step"] == index and r["role"] == "solver"]
            if not rows and index == 5 and record["turns"] <= 5:
                continue
            _require(len(rows) == 1, "missing or ambiguous main sample")
            original[arm, index] = _exchange(active, rows[0], task, arm, index, plan["config"],
                                             plan["policy"]["max_tokens"], "solver")
    first = original["fixed", 0][0]
    _require(original["ead", 0][0] == first and len(first) == 2
             and [m["role"] for m in first] == ["system", "user"], "initial prompt mismatch")
    _require(len(original["rb", 0][0]) == 2, "invalid RB prompt")
    if ("fixed", 5) in original:
        _require(original["fixed", 5][0][:2] == first, "fixed prefix header changed")
    return original, math.fsum(charges)


def probe(t, plan, client_cls):
    """Return None until all three runs are solved, then return the persisted result."""
    _require(t in plan["tasks"] and plan["probes"], "unplanned probe")
    folders = {}
    for arm in ARMS:
        solved = list((ROOT / "runs" / arm / t).glob("attempt-*/solved.json"))
        if not solved:
            return None
        _require(len(solved) == 1, "ambiguous solved attempt")
        folders[arm] = solved[0].parent
    base = ROOT / "probes" / t
    with _exclusive(base):
        done = base / "done.json"
        if done.exists():
            result = read(done)
            _require(result["plan"] == plan["id"] and result["task"] == t, "different probe plan")
            _require(sha((base / "blind.json").read_bytes()) == result["blind_sha"], "changed export")
            return result
        originals, main_spent = _primary(t, plan, folders)
        policy, cfg = plan["policy"], plan["config"]
        limit, cap = policy["max_tokens"], policy["cap_CNY"]
        deadline = time.monotonic() + policy["wall_after_admission"]
        cells, missing, blind = [], [], []
        for index in (0, 5):
            if ("fixed", index) not in originals:
                missing.append(dict(index=index, reason="fixed had no sixth proposal"))
                continue
            # Replace both original header messages. The RB memory can be in either.
            tail = originals["fixed", index][0][2:]
            for arm in ARMS:
                ctx = originals[arm, 0][0] + tail
                temp = temperature(arm, index)
                body = _body(ctx, cfg, temp, limit)
                body_hash = sha(serial(body))
                samples = []
                if (arm, index) in originals:
                    source_ctx, sample = originals[arm, index]
                    _require(ctx == source_ctx, "reuse context mismatch")
                    samples.append(sample)
                for draw in range(len(samples), 4):
                    slot = base / "draws" / f"{index}-{arm}-{draw}"
                    intent = dict(task=t, plan=plan["id"], arm=arm, index=index, draw=draw, body_sha=body_hash)
                    if slot.exists():
                        _require(read(slot / "intent.json") == intent, "changed probe intent")
                    else:
                        _require(not (ROOT / "HOLD").exists(), "held")
                        paid = math.fsum(_ledger(d.parent)[1] for d in base.glob("draws/*/calls.jsonl"))
                        remaining = cap - main_spent - paid
                        if remaining < cap_cost(serial(body), limit):
                            raise Budget("combined main and probe cost cap")
                        save(slot / "intent.json", intent)
                        client = client_cls(slot, arm, t, cfg, deadline=deadline, cap=remaining)
                        try:
                            client.ask(ctx, temp, index, role="probe", limit=limit, retries=0)
                        except Fault:
                            if not (slot / "calls.jsonl").exists():
                                raise
                    rows, _ = _ledger(slot)
                    _require(rows and all(r["event"] == "error" for r in rows[:-1])
                             and rows[-1]["event"] in ("ok","error"), "unresolved probe request, no replay")
                    _require(all(r["body_sha"] == body_hash for r in rows), "retry changed body")
                    if rows[-1]["event"] == "error":
                        missing.append(dict(arm=arm,index=index,draw=draw,reason=rows[-1]["error"],uid=rows[-1]["uid"]))
                        continue
                    sent, sample = _exchange(slot, rows[-1], t, arm, index, cfg, limit, "probe")
                    sample["errors_before_success"] = len(rows)-1
                    _require(sent == ctx and sample["body_sha"] == body_hash, "probe context drift")
                    samples.append(sample)
                cell = dict(index=index, arm=arm, temperature=temp, input_sha=sha(serial(ctx)),
                            body_sha=body_hash, samples=samples)
                for sample in samples:
                    sample["blind_id"] = secrets.token_hex(16)
                    blind.append(dict(id=sample["blind_id"], index=index, response=sample["response"]))
                cells.append(cell)
        secrets.SystemRandom().shuffle(blind)
        save(base / "blind.json", blind)
        paid = math.fsum(_ledger(d.parent)[1] for d in base.glob("draws/*/calls.jsonl"))
        result = dict(task=t, plan=plan["id"], finished=now(), cells=cells, missing=missing,
                      main_spent=main_spent, probe_spent=paid, cap_CNY=cap,
                      blind_sha=sha((base / "blind.json").read_bytes()))
        save(done, result)
        return result
