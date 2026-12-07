"""Replay the evidence-routing decision at recorded v8 Critic faults, with original PNG bytes."""
import base64
import hashlib
import inspect
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[1]
sys.path[:0] = [str(HERE.parent / "src"), str(WORK / "SAGE_v6/experiments")]
from sage9 import Graph, Reply, Settings
from sage9.runtime import Episode
from server_command import run


def collect(manifest):
    import base64
    from hashlib import sha256
    import json
    from pathlib import Path

    root = Path("/data/share/lizh639/sage-v8-semantic-frozen66-20261206/test")
    outputs, pixels = [], {}
    for task in manifest:
        attempt = root / task["task"] / task["attempt"]
        assert sha256((attempt / "grade.json").read_bytes()).hexdigest() == task["grade_sha256"]
        raw = (attempt / "events.jsonl").read_bytes()
        requests = {}
        for event in map(json.loads, raw.splitlines()):
            role = event.get("role")
            if role == "critic" and event["event"] == "request":
                requests[event["number"]] = event
                continue
            elif role == "critic" and event["event"] == "reply" and task["episode_status"] == "unverified":
                req = requests[event["number"]]
                if len(req["frames"]) != 2:
                    continue
                kind = "second_inspect"
            elif (role == "critic" and event["event"] == "invalid_role_reply"
                  and event["reason"] == "evidence must cite frames actually shown to this Critic"):
                req = requests[event["source_request"]]
                kind = "unseen_citation"
            else:
                continue
            text = event["text"].strip()
            if text.startswith("```json") and text.endswith("```"):
                text = text[len("```json"):-3].strip()
            try:
                value = json.loads(text)
            except ValueError:
                continue
            if kind == "second_inspect" and set(value) != {"inspect"}:
                continue
            frames = req["frames"]
            archive = req["state"]["available_frames"]
            missing = ([value["inspect"]] if kind == "second_inspect" else
                       [f for check in value["checks"] for f in check["frames"] if f not in frames])
            assert missing and all(f in archive and f not in frames for f in missing)
            for frame in frames + missing:
                if frame not in pixels:
                    data = (attempt / (frame + ".png")).read_bytes()
                    assert sha256(data).hexdigest() == frame
                    pixels[frame] = base64.b64encode(data).decode()
            outputs.append(dict(task=task["task"], score=task["score"], kind=kind, request=req["number"],
                                events_sha256=sha256(raw).hexdigest(), frames=frames, archive=archive,
                                criteria_count=len(req["state"]["criteria"]), response=value, missing=missing))
    return dict(examples=outputs, pixels=pixels)


class StopAtNewModelCall(Exception):
    """Real evidence delivery is observable; a new counterfactual verdict is unavailable."""


def replay(case, pixels):
    current = case["frames"][-1]
    prior = case["frames"][:-1]
    archive = {key: pixels.get(key) for key in case["archive"]}
    proposed = iter([{"inspect": key} for key in prior] + [case["response"]])
    calls = []

    class FrozenCritic:
        def complete(self, _, state, images):
            delivered = [hashlib.sha256(blob).hexdigest() for _, blob in images]
            assert sorted(delivered) == state["observed_frame_ids"]
            calls.append(delivered)
            try:
                return Reply(json.dumps(next(proposed)), 0, 0)
            except StopIteration:
                raise StopAtNewModelCall

    episode = Episode("historical evidence-request replay", None, FrozenCritic(), Graph(), Settings(), None)
    episode.frame, episode.frame_id = pixels[current], current
    state = dict(criteria=[{}] * case["criteria_count"], available_frames=case["archive"], current_frame_id=current)
    # Stop before fabricating an answer to the first new multimodal request. Session normally
    # converts client exceptions into model errors, so observe that boundary directly here.
    episode.request = lambda role, state, images=None: episode.model.complete(role, state, images).text
    try:
        episode.review_with_evidence(state, archive)
    except StopAtNewModelCall:
        assert calls[-2] == case["frames"]
        assert calls[-1] == prior + [case["missing"][0], current]
    else:
        raise AssertionError("Expected a fresh model decision after the requested pixels")
    return dict(task=case["task"], request=case["request"], historical_score=case["score"],
                event_file_sha256=case["events_sha256"], trigger=case["kind"],
                originally_shown=case["frames"], historical_missing=list(dict.fromkeys(case["missing"])),
                delivered_in_next_request=calls[-1])


def main():
    source = WORK / "SAGE_v8/runs/wz7-frozen66-20261206/final-results.json"
    manifest = json.loads(source.read_bytes())["rows"]
    script = inspect.getsource(collect) + "\nimport json,sys\nprint(json.dumps(collect(json.load(sys.stdin))))"
    extracted = json.loads(run(script, json.dumps(manifest), timeout=180))
    pixels = {k: base64.b64decode(v, validate=True) for k, v in extracted["pixels"].items()}
    results = [replay(case, pixels) for case in extracted["examples"]]
    summary = {"unit": "historical Critic reply", "no_new_model_verdict": True,
               "distinct_pngs_hash_checked": len(pixels), "events": results}
    (HERE / "critic-replay.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"{len(results)} historical review replies; {len(pixels)} original PNGs hash-checked")


if __name__ == "__main__":
    main()
