"""Four-arm, same-history candidate draws. Proposals are never executed here."""
from functools import lru_cache
from pathlib import Path
import random
import uuid

from analyze import command
from wire import ROOT, Fault, now, read, save, serial, sha

ARMS = ("fixed", "high", "linear", "delta")
OLD = ROOT / "delta01" / "confirmed" / "proposals"


def require(test, reason):
    if not test:
        raise Fault(reason)


@lru_cache(maxsize=30)
def snapshot(task):
    # The original snapshot reader validates the signed plan and wire exchanges.
    import delta_probes as original
    original.p = original.mkplan()
    require(task in original.p["tasks"], "unknown target")
    return original.snapshot(task)


def _prefix(state):
    from delta_common import node_call
    return node_call("delta_prefix.mjs", state)


def _source(meta, design):
    """Reuse fixed and delta together, only from a completed confirmed draw."""
    old = OLD / meta["task"] / str(meta["index"]) / str(meta["draw"])
    if not (old / "done.json").is_file():
        return None
    ds = read(OLD / "design.json")
    require(ds["id"] == sha(serial({k:v for k,v in ds.items() if k != "id"}))
            and ds["base_plan"] == meta["base_plan"], "wrong archived plan")
    cfg = ds["spec"]["effective_config"]
    require(cfg == read(OLD.parent / "selected.json")["config"], "wrong archived API")
    current = design.get("spec", {}).get("effective_config") or design.get("config")
    if current:
        require(all(cfg.get(k) == current.get(k) for k in
                    ("path", "model", "returned", "group", "extra", "version")), "API mismatch")
    fields = {k:meta[k] for k in ("task", "index", "draw", "history_sha", "native", "count", "scheduled")}
    fields["plan"] = ds["id"]
    require(any(r["task"] == meta["task"] and r["index"] == meta["index"]
                and r["digest"] == meta["state_sha"] for r in ds["spec"]["states"]), "state mismatch")
    for filename in ("done.json", "fixed/choice.json", "delta/choice.json"):
        row = read(old / filename)
        require(all(row[k] == v for k,v in fields.items()), "archived draw mismatch")
    return old


def run_draw(root, task, ix, draw, ask, *, reuse=False):
    """Caller owns scheduling, model credentials, metering and physical retry policy."""
    from ft_common import temperature
    root = Path(root).resolve()
    require(not any(p.resolve() in (root, *root.parents)
                    for p in (ROOT / "delta01", ROOT / "probes", ROOT / "runs")), "historical path")
    plan = read(ROOT / "plan.json")
    require(task in plan["tasks"] and ix in (0, 5) and draw in range(4), "invalid draw")
    design = read(root / "design.json") if (root / "design.json").exists() else {}
    d = root / task / str(ix) / str(draw)
    state = snapshot(task)[ix]
    base = state["history"]
    meta = dict(task=task, index=ix, draw=draw, plan=design.get("id", plan["id"]),
                base_plan=plan["id"], history_sha=sha(serial(base)), state_sha=sha(serial(state)),
                reuse_requested=reuse, temperatures={a:temperature(a, ix) for a in ARMS})
    if (d / "done.json").exists():
        done = read(d / "done.json")
        require(all(done[k] == v for k,v in meta.items()), "completed draw changed")
        return done
    res = _prefix(state)
    require(bool(res["request"]) == (ix == 5), "unexpected planning phase")
    meta.update(native=res["natural"], count=res["count"], scheduled=state["scheduled"], accepted=None)
    old = _source(meta, design) if reuse else None
    order = list(ARMS)
    random.Random(sha(serial([task, ix, draw]))).shuffle(order)
    meta.update(order=order, reused=["fixed", "delta"] if old else [])
    intent = d / "intent.json"
    if not intent.exists():
        save(intent, meta)
    require(read(intent) == meta, "draw changed during recovery")

    def response(arm, msgs, role="probe"):
        slot = d / arm / role
        temp = meta["temperatures"][arm]
        key = dict(messages_sha=sha(serial(msgs)), T=temp)
        if arm in meta["reused"]:
            src_arm = "delta_shared" if role == "semantic_planner" else arm
            path = old / src_arm / (role + ".json")
        else:
            path = slot / "ft_response.json"
            if not path.exists():
                slot.mkdir(parents=True, exist_ok=True, mode=0o700)
                reply = ask(slot, arm, task, msgs, temp, role)
                require(isinstance(reply, str) and reply.strip(), "missing probe response")
                save(path, dict(**key, text=reply, at=now()))
        answer = read(path)
        require(all(answer[k] == v for k,v in key.items()), "probe request mismatch")
        return answer["text"]

    if res["request"]:
        req = res["request"]
        msgs = [dict(role="system", content=req["system"]),
                dict(role="user", content=serial(req["payload"]).decode())]
        reply = response("delta", msgs, "semantic_planner")
        res = _prefix(dict(state, reply=reply))
        meta.update(accepted=res["accepted"], phase=res["phase"], active=res["active"])
        save(d / "planner.json", dict(**meta, events=res["events"]))
    for a in order:
        msgs = res["messages"] if a == "delta" else base
        answer = response(a, msgs)
        row = dict(**meta, command=command(answer), arm=a, T=meta["temperatures"][a],
                   messages_sha=sha(serial(msgs)), response_sha=sha(answer.encode()))
        if a in meta["reused"]:
            source = old / a / "choice.json"
            saved = read(source)
            require(all(saved[k] == row[k] for k in ("arm","T","command","accepted")), "archive drift")
            row.update(source=str(source.relative_to(ROOT)), source_sha=sha(source.read_bytes()))
        f = d / a / "choice.json"
        if not f.exists():
            save(f, dict(**row, blind=uuid.uuid4().hex))
        saved = read(f)
        require(saved == dict(**row, blind=saved["blind"]), "choice mismatch")
    done = dict(**meta, at=now())
    save(d / "done.json", done)
    return done


def export_blind(root):
    """Atomically export completed draws, including invalid/empty command proposals."""
    root = Path(root)
    rows, seen = [], set()
    for file in root.glob("*/*/*/done.json"):
        meta = read(file)
        for arm in ARMS:
            r = read(file.parent / arm / "choice.json")
            require(r["arm"] == arm and r["blind"] not in seen and
                    all(r[k] == v for k,v in meta.items() if k != "at"), "mismatched choice")
            seen.add(r["blind"])
            rows.append(dict(task=r["task"], index=r["index"], id=r["blind"], command=r["command"]))
    rows.sort(key=lambda r:(r["task"], r["index"], r["id"]))
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = root / ("blind.jsonl.tmp-" + uuid.uuid4().hex)
    temp.write_bytes(b"".join(serial(r) + b"\n" for r in rows))
    temp.replace(root / "blind.jsonl")
    return len(rows)
