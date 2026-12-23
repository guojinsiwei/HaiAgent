"""Replay two real frozen SWE-Gym forks in their original images without an API."""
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
            if number > len(tape):
                engine.save(out/"offline-boundary.json", dict(number=number, paid_requests=0))
                return self.send_error(403, "end of offline fixture")
            body = tape[number-1]["body"]
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(body.encode())

    with patch.object(fixture.mock, "Fixture", Handler):
        with fixture.mock.local(job, policy, out, offline, correct=True, repair=False) as sock:
            yield sock


def run(job, spec, audit, parent):
    try:
        engine.invoke(job, spec, audit, parent=parent, test_gate=until_fork)
    except RuntimeError as exc:
        if str(exc) != "provider or time limit stop" or not (audit/"offline-boundary.json").exists():
            raise
    engine.check(engine.read(audit/"offline-boundary.json")["number"] == len(tape)+1, "wrong boundary")
    return True



def test(batch):
    global tape
    d=engine.ROOT.parent/"delta-r52-train-20261215-r3p"/"runs"/batch
    b=engine.read(d/"batch.json")
    row,=b["rows"]
    source=d/engine.digest(row["id"])[:16]
    tape=engine.read(source/"parent/audit/tape.json")["tape"]
    assert [x["role"] for x in tape][-1]=="semantic_planner"
    root=Path(tempfile.mkdtemp(dir=engine.ROOT,prefix="offline-"+batch+"-"))
    print("REAL_FIXTURE",row["id"],root,flush=True)
    prefix=parent=None
    class Boundary(Exception):pass
    for arm in ["parent","child"]:
        job=engine.make(row,arm,engine.digest([batch,root.name]),b["arms"]["swegym"][arm],prefix)
        out=root/arm/"audit";out.mkdir(parents=True)
        def exercise(spec):
            engine.check(spec["image"]==row["image_id"],"image drift")
            run(job,spec,out,parent)
            raise Boundary
        try:host.evaluate(job,out,root/arm/"scratch",exercise,manifest=engine.ROOT/"all.json",**engine.launch.META)
        except Boundary:pass
        if not parent:
            prefix=engine.prefix_info(out);parent=out
            assert prefix["requests"]==len(tape)
        else:
            proof=engine.read(out/"prefix-proof.json")
            assert proof["verified"] and prefix["state_sha"]==proof["state_sha256"] and proof["first_paid_logical"]==len(tape)+1
            print("REAL_FORK_OK",batch,proof["state_sha256"],flush=True)
if __name__=="__main__":
    engine.setup()
    import sys
    for batch in sys.argv[1:]:test(batch)
