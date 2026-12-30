"""Seal public tool prefixes from five failed TB2.1 runs. Never replay a command.

The cut counts raw DSH tool_result events, including denied calls. Only completed
public tools enter records. All five manually checked cuts precede any actual
file write. The solver may receive instruction and records only.
"""
import hashlib
import json
from pathlib import Path


BASE = Path("/EXAMPLE_WORKSPACE")
REVISION = "12b7565679ce5006230b820666353673a133db93"
FIRST = "delta-five-20261217/term/tb21"
SECOND = "dv5-pair25-20261219/tbnew/tasks"
# Each pin binds the ordered SHA-256 digests of the source bytes read by point().
POINTS = (
    ("gcode-to-text", 4, FIRST, "dv4-five25-20261219/five/runs/842c10b9f8337a675d91",
     "No module named 'PIL'", (), "80e9ae13be76485e0de9bf9ed60ade6ba895acf7694ed5a405c4f435d956375f"),
    ("path-tracing", 2, FIRST, "dr-five25-20261219/five/runs/b407ff50806029311f21",
     "python: command not found", (), "685aa56e169977c531e106238a8cfeb6daf3807f4a3901a74990e60e825088e1"),
    ("raman-fitting", 5, SECOND, "dv4-original-25-20261219/live/runs/9455e29c6c110d6b66de",
     "No module named 'numpy'", (3,), "3e3aa040a9c294637eaffb7ddfc4b4c9f82fea7267117e47a1d038d3e1735aee"),
    ("merge-diff-arc-agi-task", 6, SECOND, "dv4g-25-20261219/live/runs/616611bcf41f109d4642",
     "/usr/bin/git", (1,), "ec28c47faba42e441b2e9b71116a0381ec3999200946c6d87f134ef29f5668e1"),
    ("chess-best-move", 8, SECOND, "dv5-pair25-20261219/live/runs/e88b38bb909b793d0cd5",
     "file: command not found", (1, 4, 6), "39bf6347f00af78524a476c162246dca4a9cc244bb69dab60d68f912abcc8df9"),
)


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def prefix(path, cut):
    raw = bytearray()
    pending, seen, records, skipped = {}, set(), [], []
    index = 0
    with path.open("rb") as stream:
        for line in stream:
            raw.extend(line)
            if not line.strip():
                continue
            e = json.loads(line)
            if e["type"] == "tool_call":
                key = e["callId"]
                check(key and key not in seen, "duplicate tool call")
                seen.add(key)
                pending[key] = e
            elif e["type"] == "tool_result":
                index += 1
                call = pending.pop(e["callId"])
                if e["status"] == "error":
                    # Reject old policy gates and an unexecuted image read.
                    check('"executed":false' in e["result"] or
                          (call["tool"] == "read_image" and "does not declare image input" in e["result"]),
                          "unexpected tool error")
                    skipped.append(index)
                else:
                    check(e["status"] == "completed" and call["tool"] in {"bash", "read", "glob", "grep"}
                          and '"executed":false' not in e["result"], "unexpected tool")
                    records.append(dict(tool=call["tool"], input=call["input"],
                                        status=e["status"], result=e["result"]))
                if index == cut:
                    break
    check(index == cut and not pending, "incomplete cut")
    return bytes(raw), records, tuple(skipped)


def point(task, cut, cohort, run, marker, skip, pin):
    root = BASE / run
    audit = root / "parent/audit"
    paths = [root / "outcome.json", audit / "official.json", audit / "benchmark-receipt.json",
             audit / "verifier/ctrf.json", audit / "verifier/reward.txt",
             BASE / cohort / task / "instruction.md"]
    dsh = audit / "dsh.jsonl"
    raw, records, skipped = prefix(dsh, cut)
    data = [p.read_bytes() for p in paths]
    hashes = [hashlib.sha256(blob).digest() for blob in data + [raw]]
    check(hashlib.sha256(b"".join(hashes)).hexdigest() == pin, task + " source changed")
    out, official, receipt, ctrf = map(json.loads, data[:4])
    check(out["status"] == "scored" and out["job"] == root.name and
          out["task"] == official["id"] == receipt["id"] == "tb21:" + task and
          out["score"] == official["score"] == receipt["score"] == 0 and
          receipt["revision"] == REVISION and data[4].strip() == b"0" and
          receipt["tests"] == ctrf["results"]["summary"] and receipt["tests"]["failed"] > 0,
          task + " expected a verified failure")
    check(skipped == skip and marker in records[-1]["result"], task + " boundary changed")
    models = [v for v in out["versions"] if v["role"] == "solver"]
    check(len(models) == 1 and models[0]["requested"] == models[0]["returned"] == "gpt-6.2-sol",
          task + " source model changed")
    source = dict(run=str(root), experiment=out["experiment"], label=out["label"],
                  solver=models[0], versions=out["versions"], score=0, revision=REVISION,
                  files={str(p): digest.hex() for p, digest in zip(paths, hashes)},
                  dsh=str(dsh), prefix_bytes=len(raw), prefix_sha256=hashes[-1].hex(),
                  skipped=list(skipped), workspace="before first successful write")
    return dict(task=task, instruction=data[5].decode("utf-8"), id=pin, cut=cut,
                image=receipt["image_id"], initial_sha=receipt["initial_sha"],
                source_sha=receipt["source_sha"], records=records, source=source)


def build():
    points = [point(*item) for item in POINTS]
    check(len({p["id"] for p in points}) == len({p["task"] for p in points}) == 5,
          "duplicate source")
    return points


if __name__ == "__main__":
    dest = Path(__file__).resolve().with_name("targets.json")
    payload = (json.dumps(build(), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if dest.exists():
        check(dest.read_bytes() == payload, "targets.json already exists with different inputs")
    else:
        with dest.open("xb") as out:
            out.write(payload)
    print(dest, hashlib.sha256(payload).hexdigest())
