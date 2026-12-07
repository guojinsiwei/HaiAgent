"""Find prior pointer misses using successful trajectories for the same task and frame."""
from collections import defaultdict
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import struct


def actions(directory, bench):
    if bench == "os2":
        p = directory/"episode/trajectory.json"
        if p.exists():
            transitions = json.loads(p.read_text()).get("transitions", [])
            if transitions:
                yield directory/"episode/initial.png", transitions[0].get("action", {}), 1
        return
    if bench == "vab":
        p = directory/"gui-trajectory.jsonl"
        if p.exists():
            rows = [json.loads(line) for line in p.read_text().splitlines()]
            receipts = {r["step"] for r in rows if r.get("event") == "gui_receipt"}
            for row in rows:
                if row.get("event") == "gui_intent" and row["step"] in receipts:
                    yield directory/"screenshots"/f'{row["step"]-1:02d}.png', row["action"], row["step"]
        return
    p = directory/"gui.jsonl"
    if p.exists():
        for n, line in enumerate(p.read_text().splitlines()):
            yield directory/f"frame-{n:02d}.png", json.loads(line), n+1


@lru_cache(maxsize=32768)
def signature(path):
    data = path.read_bytes()
    return hashlib.sha256(data).hexdigest(), struct.unpack(">II", data[16:24])


def find(root):
    references = defaultdict(list)
    cases = []
    for p in sorted((root/"runs").glob("*/*/*/*/result.json")):
        family, bench, method, task = p.parent.relative_to(root/"runs").parts
        if (p.parent/"assigned-to-WZ7.json").exists():
            continue
        result = json.loads(p.read_text())
        score = result.get("official_score", result.get("score"))
        if result.get("effective") is False or score is None:
            continue
        if score == 0 and family == "gemini":
            cases.append((p, bench, method, task))
        if score != 1:
            continue
        for frame, action, step in actions(p.parent, bench):
            if not frame.is_file() or action.get("type") not in ("click", "hover"):
                continue
            key = (bench, task, signature(frame)[0], action["type"])
            references[key].append((action["x"], action["y"], family, method, step))
    found = []
    for p, bench, method, task in cases:
        hits = []
        for frame, action, step in actions(p.parent, bench):
            if not frame.exists() or action.get("type") not in ("click","hover"):
                continue
            x, y = action["x"], action["y"]
            if not all(type(v) is int and 0 <= v <= 1000 for v in (x,y)):
                continue
            sha, (w,h) = signature(frame)
            for u,v,f,m,n in references[bench,task,sha,action["type"]]:
                old = math.hypot(x-u,y-v)
                new = math.hypot(x*w/1000-u,y*h/1000-v)
                if new <= 25 and old >= 45 and new <= old/3:
                    hits.append(dict(step=step,original=[x,y],target=[u,v],frame=sha,
                                     reference=[f,m,n],before=round(old,2),after=round(new,2)))
        if hits:
            hits.sort(key=lambda i:(i["step"],i["after"]))
            found.append(dict(benchmark=bench,method=method,task=task,evidence=hits[0],
                              result_sha256=hashlib.sha256(p.read_bytes()).hexdigest()))
    return found


if __name__ == "__main__":
    print(json.dumps(find(Path.cwd())))
