"""Read-only WZ7 comparison of the two Solver parsers against v8's recorded replies."""
import base64
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "SAGE_v6/experiments"))
from server_command import run

REMOTE = r'''
import base64, hashlib, json, struct, sys, types
from collections import Counter
from dataclasses import asdict
from io import BytesIO
from pathlib import Path
from PIL import Image
r = Path("/data/share/lizh639/sage-v8-semantic-frozen66-20261206")
ref = r.parent / "sage-v4-v5-learning-step8-20261125"
sys.path[:0] = [str(r/"src"), str(ref)]
from sage8 import actions as old
from shared_gui import install_action_validation
files = json.load(sys.stdin)
pkg = types.ModuleType("sage9")
pkg.__path__ = []
sys.modules["sage9"] = pkg
for name in ("core", "actions", "osworld"):
    module = types.ModuleType("sage9." + name)
    module.__package__ = "sage9"
    sys.modules[module.__name__] = module
    exec(compile(base64.b64decode(files[name]), name, "exec"), module.__dict__)
new = sys.modules["sage9.actions"]
for name in ("sage8","sage9"):
    install_action_validation(package=name)
def decode(parser, text, png, **options):
    try:
        return [asdict(a) for a in parser(text, png, **options)], None
    except (ValueError, TypeError, KeyError) as e:
        return None, str(e)
counts = Counter()
changed = []
png_by_size = {}
for task in json.loads((r/"tasks.json").read_bytes()):
    paths = [p for p in (r/"test"/task["id"]).glob("attempt-*/grade.json")
             if json.loads(p.read_bytes()).get("wz7_cleanup_verified") and json.loads(p.read_bytes())["status"]=="graded"]
    assert len(paths) == 1
    folder = paths[0].parent
    counts["tasks"] += 1
    requests = {}
    for line in (folder/"events.jsonl").read_text().splitlines():
        event = json.loads(line)
        if event.get("role") != "solver":
            continue
        if event["event"] == "request":
            requests[event["number"]] = event["frames"][0]
        if event["event"] != "reply":
            continue
        frame = requests[event["number"]]
        with (folder/(frame+".png")).open("rb") as stream:
            header = stream.read(24)
        assert header[:8] == b"\x89PNG\r\n\x1a\n"
        size = struct.unpack(">II", header[16:24])
        if size not in png_by_size:
            buffer = BytesIO()
            Image.new("1", size).save(buffer, format="PNG")
            png_by_size[size] = buffer.getvalue()
        text = event["text"] if event["finish"]=="stop" else ""
        before, err = decode(old.parse_sequence, text, png_by_size[size])
        after, _ = decode(new.parse_sequence, text, png_by_size[size], extended=True)
        counts["solver_replies"] += 1
        if before is not None:
            assert before == after, (task["id"], event["number"])
            counts["previously_accepted_identical"] += 1
        elif after is not None:
            counts["newly_accepted"] += 1
            changed.append(dict(task=task["id"], request=event["number"], reason=err,
                                action_kinds=[a["kind"] for a in after],
                                reply_sha256=hashlib.sha256(text.encode()).hexdigest()))
        else:
            counts["rejected_by_both"] += 1
print(json.dumps(dict(counts=counts, changes=changed,
    validation="Same literal Solver output and original screenshot dimensions; both parsers use the WZ7 scroll bound. No model, GUI dispatch, repair, or simulated score.")))
'''

if __name__ == "__main__":
    src = ROOT / "SAGE_v9/src/sage9"
    sources = {name: (src / (name + ".py")).read_bytes() for name in ("core", "actions")}
    files = {name: base64.b64encode(data).decode() for name, data in sources.items()}
    # The external action validator also patches an OSWorld module alias. No desktop is loaded here.
    files["osworld"] = base64.b64encode(b"from .actions import validate").decode()
    python = "/data/share/lizh639/sage-3.0.3-zhb186-20261120/.venv/bin/python"
    remote_command = f"import os; os.execv({python!r}, [{python!r}, '-B', '-c', {REMOTE!r}])"
    report = json.loads(run(remote_command, json.dumps(files), timeout=120))
    report["source_sha256"] = {name + ".py": sha256(data).hexdigest() for name, data in sources.items()}
    out = Path(__file__).with_name("action-replay.json")
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(report["counts"])
