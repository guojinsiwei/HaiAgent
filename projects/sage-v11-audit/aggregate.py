"""Read the 60 official paired episodes and count observed controller behavior."""
import inspect
import json
from pathlib import Path
import sys


def audit():
    from collections import Counter
    from hashlib import sha256
    from pathlib import Path
    import json

    def read(path):
        return json.loads(path.read_bytes())

    root = Path("/data/share/lizh639/sage-v9-v10-wz7-paired30-20261206")
    status = read(root / "status.json")
    tasks = read(root / "tasks.json")
    cases = []
    for arm in ("v9", "v10"):
        for row in sorted(status["arms"][arm]["completed"], key=lambda r: r["index"]):
            tid = row["task"]
            attempt = 1 if row["official"] else 2
            d = root / arm / "test" / tid / ("attempt-%03d" % attempt)
            g = read(d / "grade.json")
            assert g["task_id"] == tid and g["status"] == "graded"
            assert g["task_sha256"] == sha256(json.dumps(tasks[row["index"]], sort_keys=True).encode()).hexdigest()
            assert read(d / "cleanup-verified.json")["removed"] and g["wz7_cleanup_verified"]
            e = [json.loads(line) for line in (d / "events.jsonl").read_bytes().splitlines()]
            n = Counter(x["event"] for x in e)
            dispatch = [x for x in e if x["event"] == "dispatch"]
            effect = [x for x in e if x["event"] == "effect"]
            assert len(dispatch) == len(effect)
            sequence_lengths = [len(x["actions"]) for x in e if x["event"] == "action_sequence"]
            longest_wait = wait_run = unchanged_wait = same_frames = 0
            for before, after in zip(dispatch, effect):
                same = before["frame"] == after["frame"]
                same_frames += same
                wait = before["action"]["kind"] == "wait"
                unchanged_wait += same and wait
                wait_run = wait_run + 1 if wait else 0
                longest_wait = max(longest_wait, wait_run)
            m = [x["observation"] for x in e if x["event"] == "memory_observation"]
            kinds = Counter(x["action"]["kind"] for x in dispatch)
            end = next(x for x in reversed(e) if x["event"] == "end")
            bad = [x for x in e if x["event"] in {"invalid_action","invalid_role_reply"}]
            last_bad = [dict(event=x["event"], role=x.get("role","solver"), reason=x.get("reason"),
                             text=x.get("text","")[-1600:]) for x in bad[-2:]] if end["status"]=="protocol_error" else []
            if end["status"] == "protocol_error" and last_bad and last_bad[-1]["event"] == "invalid_action":
                bad_reply = bad[-1]
                request = next(x for x in e if x["event"] == "request" and x["number"] == bad_reply["source_request"])
                frame = request["frames"][-1]
                png = (d / (frame + ".png")).read_bytes()
                assert sha256(png).hexdigest() == frame and png[:8] == bytes.fromhex("89504e470d0a1a0a")
                last_bad[-1].update(text=bad_reply["text"], request=request["number"], frame=frame,
                                    frame_size=[int.from_bytes(png[i:i+4],"big") for i in (16,20)],
                                    second_proposal=request["state"].get("_single_action_retry") is True)
            cases.append(dict(arm=arm, index=row["index"], task=tid, attempt=attempt, score=g["score"],
                              terminal_detail=end.get("detail","")[:300], last_invalid=last_bad,
                              status=end["status"], calls=end["calls"], tokens=end["tokens"], actions=len(dispatch),
                              kinds=kinds, same_frames=same_frames, unchanged_wait=unchanged_wait,
                              longest_wait=longest_wait, stagnant=sum(x.get("stalled",0)>=2 for x in effect),
                              max_stagnant=max((x.get("stalled",0) for x in effect),default=0),
                              replan=sum(x.get("replan") is True for x in m), monitor=len(m),
                              progress=sum(x.get("progress") is True for x in m),
                              sequence_lengths=sequence_lengths, events=n))
    summaries = {}
    for arm in ("v9", "v10"):
        summaries[arm] = {}
        for label in ("full", "nonfull"):
            rows = [r for r in cases if r["arm"]==arm and (r["score"]==1)==(label=="full")]
            events = Counter()
            kinds = Counter()
            for r in rows:
                events.update(r["events"])
                kinds.update(r["kinds"])
            sums = {k:sum(r[k] for r in rows) for k in ("calls","tokens","actions","stagnant","replan","monitor",
                                                         "progress","unchanged_wait","same_frames")}
            summaries[arm][label] = dict(count=len(rows), reasons=Counter(r["status"] for r in rows),
                                         sums=sums, kinds=kinds, events=events,
                                         max_wait_run=max(r["longest_wait"] for r in rows),
                                         max_stagnant=max(r["max_stagnant"] for r in rows))
    return dict(cases=cases, summaries=summaries)


if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    sys.path.insert(0,str(here.parents[1] / "SAGE_v6/experiments"))
    from server_command import run
    data = json.loads(run(inspect.getsource(audit) + "\nimport json;print(json.dumps(audit()))",timeout=120))
    (here / "aggregate.json").write_text(json.dumps(data,indent=2) + "\n",encoding="utf-8")
    for arm, groups in data["summaries"].items():
        for label,g in groups.items():
            print(arm,label,g["count"],g["reasons"],g["sums"],g["kinds"],g["max_wait_run"])
