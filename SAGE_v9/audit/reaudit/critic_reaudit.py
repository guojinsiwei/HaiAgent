"""Replay terminal Critic validation against the original, hash-pinned WZ7 attempts."""
from collections import Counter
import base64
from hashlib import sha256
import inspect
from io import BytesIO
import json
from pathlib import Path
import sys

from PIL import Image

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
WORK = PROJECT.parent
sys.path[:0] = [str(PROJECT / "src"), str(WORK / "SAGE_v6/experiments")]
sys.path.insert(0, str(PROJECT / "audit"))
import replay_critic
from sage9 import Graph, Reply, Settings
from sage9.core import object_reply
from sage9.roles import normalize_reply, validate_criteria, validate_review
from sage9.runtime import Episode
from sage9.session import Halt
from server_command import run


def collect(cases):
    from hashlib import sha256
    import json
    from pathlib import Path
    root = Path("/data/share/lizh639/sage-v8-semantic-frozen66-20261206/test")
    rows = []
    for case in cases:
        directory = root / case["id"] / case["attempt"]
        grade = (directory / "grade.json").read_bytes()
        raw = (directory / "events.jsonl").read_bytes()
        assert sha256(grade).hexdigest() == case["grade_sha256"]
        assert sha256(raw).hexdigest() == case["events_sha256"]
        lines = list(map(json.loads, raw.splitlines()))
        assert lines[-1]["event"] == "end" and lines[-1]["status"] == "verified"
        request = next(e for e in reversed(lines) if e["event"] == "request" and e["role"] == "critic")
        delivered = request["frames"]
        for frame in delivered:
            png = (directory / (frame + ".png")).read_bytes()
            assert png.startswith(b"\x89PNG\r\n\x1a\n") and sha256(png).hexdigest() == frame
        last = next(e for e in reversed(lines) if e["event"] == "reply")
        assert last["role"] in ("critic", "repair") and last["finish"] == "stop"
        rows.append(dict(id=case["id"], events_sha256=case["events_sha256"], grade_sha256=case["grade_sha256"],
                         official=json.loads(grade)["score"], state=request["state"], request=request["number"],
                         shown=delivered, verdict=last["text"], accepted_text=lines[-1]["detail"]))
    return rows


def controls():
    # Single-colour images specified here have no text or application objects at all.
    def png(colour):
        stream = BytesIO()
        Image.new("RGB", (32, 32), colour).save(stream, format="PNG")
        return stream.getvalue()
    current, old = png("white"), png("black")
    now, prior = (sha256(p).hexdigest() for p in (current, old))
    criteria = {"criteria": [{"requirement": "Exactly four slides exist.", "target": "slide deck",
                              "check": "Count four slides."}]}
    def verdict(frame, satisfied=True):
        return {"accept": True, "evidence": "I can see exactly four slides.",
                "checks": [{"criterion": 0, "frames": [frame], "satisfied": satisfied,
                            "evidence": "All four slides are visible."}]}

    def call(sequence):
        delivered = []
        class Model:
            def complete(self, role, state, images):
                assert role == "critic"
                delivered.append([sha256(p).hexdigest() for _, p in images])
                return Reply(json.dumps(sequence[len(delivered) - 1]), 0, 0)
        class StaticDesktop:
            def observe(self):
                return current
        ep = Episode("Duplicate the last two slides.", StaticDesktop(), Model(), Graph(), Settings(), None)
        ep.archive.append((prior, old))
        try:
            ep.critique("Finished.")
        except Halt as h:
            return dict(outcome=h.status, delivered=delivered)
        return dict(outcome="returned_to_solver", delivered=delivered)

    results = {
        "unsupported_global_count_and_false_pixels": call([criteria, verdict(now)]),
        "unknown_frame_twice": call([criteria, verdict("f" * 64), verdict("f" * 64)]),
        "unmet_check_twice": call([criteria, verdict(now, False), verdict(now, False)]),
        "repeated_inspect": call([criteria, {"inspect": prior}, {"inspect": prior}]),
    }
    assert [r["outcome"] for r in results.values()] == [
        "verified", "protocol_error", "protocol_error", "returned_to_solver"]
    return results


def check_existing_delivery_receipt(manifest):
    path = PROJECT / "audit/critic-replay.json"
    raw = path.read_bytes()
    receipt = json.loads(raw)
    remote = inspect.getsource(replay_critic.collect) + "\nimport json,sys\nprint(json.dumps(collect(json.load(sys.stdin))))"
    batch = json.loads(run(remote, json.dumps(manifest), timeout=180))
    pixels = {key: base64.b64decode(encoded, validate=True) for key, encoded in batch["pixels"].items()}
    assert all(sha256(data).hexdigest() == key for key, data in pixels.items())
    events = [replay_critic.replay(c, pixels) for c in batch["examples"]]
    assert events == receipt["events"]
    cases = []
    for row in events:
        delivered = set(row["delivered_in_next_request"])
        missing = row["historical_missing"]
        assert all(f not in row["originally_shown"] for f in missing)
        assert missing[0] in delivered
        cases.append(dict(task=row["task"], request=row["request"], trigger=row["trigger"],
                          missing_count=len(missing), all_delivered_in_next=all(f in delivered for f in missing),
                          historical_old_frames_needed=len(set(missing) | set(row["originally_shown"][:-1]))))
    return dict(source_sha256=sha256(raw).hexdigest(), original_pngs_rehashed=len(pixels),
                reproduced_all_recorded_delivery_events=True, events=len(cases),
                first_missing_delivered=len(cases),
                all_missing_delivered_in_next=sum(c["all_delivered_in_next"] for c in cases),
                exceeds_two_distinct_old_images=[c for c in cases if c["historical_old_frames_needed"] > 2])


def main():
    official = json.loads((WORK / "SAGE_v8/runs/wz7-frozen66-20261206/final-results.json").read_bytes())
    pairs = json.loads((PROJECT / "audit/paired-trajectory-audit.json").read_bytes())["rows"]
    hashes = {r["task_id"]: r["v8"]["events_sha256"] for r in pairs}
    cases = [dict(id=r["task"], attempt=r["attempt"], events_sha256=hashes[r["task"]],
                  grade_sha256=r["grade_sha256"]) for r in official["rows"] if r["episode_status"] == "verified"]
    remote = inspect.getsource(collect) + "\nimport json,sys\nprint(json.dumps(collect(json.load(sys.stdin))))"
    data = json.loads(run(remote, json.dumps(cases), timeout=120))
    outcomes = Counter()
    details = []
    for row in data:
        state = row["state"]
        validate_criteria({"criteria": state["criteria"]})
        value = normalize_reply("critic", object_reply(row["verdict"]), state)
        assert value["accept"] and value["evidence"] == row["accepted_text"]
        validate_review(value, criterion_count=len(state["criteria"]), available_frames=state["available_frames"],
                        shown_frames=set(row["shown"]), current_frame=state["current_frame_id"])
        score = row["official"]
        outcomes["full" if score == 1 else "zero" if score == 0 else "partial"] += 1
        details.append({k:row[k] for k in ("id", "events_sha256", "grade_sha256", "official", "request", "shown")}
                       | {"v9_validates_frozen_criteria_and_verdict": True})
        if row["id"].startswith(("9ec204e4", "ce88f674")):
            details[-1].update(original_task=state["original_task"], criteria=state["criteria"],
                               actual_accepted_verdict=value)
    report = dict(scope="Final criteria and accepted verdict from every internally verified v8 attempt, "
                        "using original delivered-frame IDs and verified PNG hashes. v9 validation only. "
                        "Synthetic negative controls use the complete v9 critique path and generated blank PNGs.",
                  no_new_provider_calls=True, no_new_desktop_episode=True, synthetic_controls=controls(),
                  existing_image_delivery_receipt=check_existing_delivery_receipt(official["rows"]),
                  v8_official_scores_for_verdicts_still_schema_valid_in_v9=outcomes,
                  distinct_frames_hash_verified=len({f for r in details for f in r["shown"]}), rows=details)
    (HERE / "critic-results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(dict(outcomes))


if __name__ == "__main__":
    main()
