"""Exercise the AppWorld ls fork in fresh DSH containers using a local socket only."""
import contextlib
import json
import os
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

import app_plan
import engine
import fixture
from delta2_evo.datasets import host

LS = "ls -la /app /opt/experiment"


def app_item(request, name):
    item = original_item(request, name)
    if name == "ordinary.txt":
        item.update(name="bash", arguments=json.dumps(dict(command=LS, workdir="/app", timeoutMs=10000, description="Inspect workspace")))
    else:
        item["arguments"] = item["arguments"].replace("/testbed/", "/app/")
    return item


original_item = fixture.read_item


@contextlib.contextmanager
def until_fork(job, policy, out, offline):
    """Reject request six deliberately. Only the first five mock replies are needed."""
    class Handler(fixture.mock.Fixture):
        def do_POST(self):
            req = json.loads(self.rfile.read(int(self.headers["content-length"])))
            if self.path == "/settle":
                self.send_response(200)
                self.end_headers()
                return
            if self.path != "/model" or req.get("model") != fixture.MODEL:
                return self.send_error(400)
            self.server.count += 1
            number = job["prefix_requests"] + self.server.count
            if number >= 6:
                engine.save(out/"offline-boundary.json", dict(number=number, paid_requests=0))
                return self.send_error(403, "end of offline fixture")
            frames = list(fixture.stream(number, req))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for event in frames:
                self.wfile.write(("data: " + json.dumps(event) + "\n\n").encode())

    with patch.object(fixture.mock, "Fixture", Handler), patch.object(fixture, "read_item", app_item):
        with fixture.mock.local(job, policy, out, offline, correct=True, repair=False) as sock:
            yield sock


def run(job, spec, audit, parent):
    try:
        engine.invoke(job, spec, audit, parent=parent, test_gate=until_fork)
    except RuntimeError as exc:
        if str(exc) != "provider or time limit stop" or not (audit/"offline-boundary.json").exists():
            raise
    engine.check(engine.read(audit/"offline-boundary.json")["number"] == 6, "wrong boundary")
    return True


def main():
    os.umask(0o077)
    image = host.image_id(app_plan.TAG)
    engine.check(image == app_plan.IMAGE, "fixture image changed")
    root = Path(tempfile.mkdtemp(prefix="offline-ls-", dir=engine.ROOT))
    print("OFFLINE_LS_ONLY", root, flush=True)
    stamp = int(time.time()) - 7200
    row = next(x for x in engine.read("app_ready.json")["train"] if x["id"]=="appworld:76f2c72_1")
    experiment = engine.digest(["offline-ls", root.name])
    parent = prefix = None
    for arm, policy in [("parent", engine.NATIVE), ("child", dict(solo="deepen", rival="contrast"))]:
        job = engine.make(row, arm, experiment, policy, prefix)
        work = root/arm/"env"/"work"
        audit = root/arm/"audit"
        audit.mkdir(parents=True)
        engine.save(audit/"fixture-only.json", dict(paid_requests=0, job=job))
        class Checked(Exception):pass
        def exercise(spec):
            for name in ["sample.py", "edge.txt"]:
                (work/name).write_text(fixture.FILES[name])
                os.utime(work/name, (stamp, stamp))
            task = work/"EVO_TASK.md"
            mt = stamp + (3600 if parent else 0)
            os.utime(task, (mt, mt))
            if parent:
                engine.check(task.stat().st_mtime - (root/"parent/env/work/EVO_TASK.md").stat().st_mtime == 3600,
                             "fixture timestamp drift absent")
            run(job,spec,audit,parent)
            raise Checked
        try:
            host.evaluate(job,audit,work.parent,exercise,manifest=engine.ROOT/"all.json",**engine.launch.META)
        except Checked:pass
        rows = engine.lines(next((audit/"kz").glob("*.jsonl")))
        receipts = [r["evidence"] for r in rows if r["event"] == "outcome"]
        engine.check([e["tool"] for e in receipts] == ["read", "read", "bash"] and
                     receipts[-1]["command"] == LS and receipts[-1]["complete"] and
                     all(name in receipts[-1]["stdout"] for name in ("client.py", "EVO_TASK.md")),
                     "expected two reads and a successful foreground listing")
        engine.check([r["action"] for r in rows if r["event"] == "train_decision"] == [policy["rival"]],
                     "wrong semantic choice")
        numbers = [e["logical_request"] for e in engine.lines(audit/"provider-events.jsonl")
                   if e["event"] == "request"]
        engine.check(numbers == list(range(job["prefix_requests"]+1, 7)), "prefix sent twice")
        if not parent:
            parent = audit
            prefix = engine.prefix_info(audit)
            tape = engine.read(audit/"tape.json")
            engine.check(prefix["requests"] == 5 and len(tape["state"]["denials"]) == 1,
                         "missing denied proposal")
        else:
            proof = engine.read(audit/"prefix-proof.json")
            engine.check(proof["verified"] and proof["state_sha256"] == prefix["state_sha"]
                         and proof["prefix_sha256"] == prefix["sha"] and proof["first_paid_logical"] == 6,
                         "invalid child proof")
    print("OFFLINE_LS_OK", root, flush=True)


if __name__ == "__main__":
    main()
