"""Apply the released Critic gates to the 28 unchanged historical acceptances."""
from collections import Counter
import argparse
from hashlib import sha256
import inspect
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[1]
sys.path[:0] = [str(HERE.parent / "src"), str(WORK / "SAGE_v6/experiments")]
from sage10.core import object_reply
from sage10.roles import normalize_reply, validate_review
from sage10.verification import evidence_problem, scoped_criteria, uniform_image
from server_command import run


def collect(cases):
    root = Path("/data/share/lizh639/sage-v8-semantic-frozen66-20261206/test")
    results = []
    for case in cases:
        out = root / case["id"] / case["attempt"]
        log = (out / "events.jsonl").read_bytes()
        grade = (out / "grade.json").read_bytes()
        assert sha256(log).hexdigest() == case["events_sha256"]
        assert sha256(grade).hexdigest() == case["grade_sha256"]
        events = list(map(json.loads, log.splitlines()))
        assert events[-1]["event"] == "end" and events[-1]["status"] == "verified"
        request = next(e for e in reversed(events) if e["event"] == "request" and e["role"] == "critic")
        reply = next(e for e in reversed(events) if e["event"] == "reply")
        assert reply["role"] in ("critic", "repair") and reply["finish"] == "stop"
        uniform = {}
        for frame in request["frames"]:
            png = (out / (frame + ".png")).read_bytes()
            assert png.startswith(b"\x89PNG\r\n\x1a\n") and sha256(png).hexdigest() == frame
            uniform[frame] = uniform_image(png)
        results.append(dict(case=case["id"], request=request["number"], state=request["state"],
                            reply=reply["text"], accepted=events[-1]["detail"], uniform=uniform,
                            score=json.loads(grade)["score"]))
    return results


def replay28():
    old = json.loads((WORK/"SAGE_v9/audit/reaudit/critic-results.json").read_bytes())
    final = json.loads((WORK/"SAGE_v8/runs/wz7-frozen66-20261206/final-results.json").read_bytes())
    attempts = {r["task"]:r["attempt"] for r in final["rows"]}
    cases = [{k:r[k] for k in ("id", "events_sha256", "grade_sha256")} | {"attempt":attempts[r["id"]]}
             for r in old["rows"]]
    source = ("import json, sys\nfrom pathlib import Path\nfrom io import BytesIO\nfrom hashlib import sha256\n"
              "from PIL import Image\n" + inspect.getsource(uniform_image) + "\n" + inspect.getsource(collect)
              + "\nprint(json.dumps(collect(json.load(sys.stdin))))")
    python = "/data/share/lizh639/sage-3.0.3-zhb186-20261120/.venv/bin/python"
    remote = f"import os; os.execv({python!r}, [{python!r}, '-B', '-c', {source!r}])"
    rows = json.loads(run(remote, json.dumps(cases), timeout=120))
    by_score = {"full": Counter(), "partial": Counter(), "zero": Counter()}
    results, images = [], set()
    for row in rows:
        state = row["state"]
        criteria = state["criteria"]
        verdict = normalize_reply("critic", object_reply(row["reply"]), state)
        assert verdict["accept"] and verdict["evidence"] == row["accepted"]
        validate_review(verdict, criterion_count=len(criteria), shown_frames=set(row["uniform"]),
                        available_frames=state["available_frames"], current_frame=state["current_frame_id"])
        try:
            scoped_criteria({"criteria": criteria}, original_task=state["original_task"])
            scope_error = None
        except ValueError as exc:
            scope_error = str(exc)
        issue = evidence_problem(criteria, verdict, row["uniform"].__getitem__)
        result = "held" if issue or scope_error else "passes"
        score = row["score"]
        by_score["full" if score == 1 else "zero" if score == 0 else "partial"][result] += 1
        images.update(row["uniform"])
        results.append(dict(task=row["case"], request=row["request"], official=score,
                            criteria_problem=scope_error, verdict_problem=issue))
    report = dict(scope="Frozen replies, real PNG hashes and exact uniformity. No new verdict, grade or paid call.",
                  hash_verified_distinct_pngs=len(images), v9_accepted=len(results),
                  new_gate_by_original_official_score=by_score, per_case=results,
                  verification_sha256=sha256((HERE.parent/"src/sage10/verification.py").read_bytes()).hexdigest())
    assert len(results) == 28 and len(images) == 45
    (HERE/"critic-replay28.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    print(by_score)


def local():
    source = WORK/"SAGE_v9/audit/reaudit/critic-results.json"
    initial = json.loads((HERE/"critic.json").read_bytes())
    examples = [row for row in json.loads(source.read_bytes())["rows"] if "original_task" in row]
    details = []
    for row in examples:
        verdict = row["actual_accepted_verdict"]
        try:
            scoped_criteria({"criteria":row["criteria"]}, original_task=row["original_task"])
            scope_problem = None
        except ValueError as exc:
            scope_problem = str(exc)
        # This local archive has frame IDs but no pixels. Exercise only the text conflict checks.
        issue = evidence_problem(row["criteria"], verdict, lambda frame:False)
        details.append(dict(task=row["id"], historical_score=row["official"], criteria_problem=scope_problem,
                            verdict_problem=issue))
    assert len(details) == 2 and sum(bool(r["criteria_problem"] and r["verdict_problem"]) for r in details) == 1
    report = dict(scope="Final source; two locally available full terminal verdicts. Text only. No model or GUI.",
                  per_case=details, source_receipt_sha256=sha256(source.read_bytes()).hexdigest(),
                  final_verification_sha256=sha256((HERE.parent/"src/sage10/verification.py").read_bytes()).hexdigest(),
                  initial_28_case_receipt=dict(file="critic.json", verified_code=initial["verification_sha256"],
                       differences="Final source narrows scope guards for selections and qualified source/destination "
                                   "objects and distinguishes retaining from deleting all but the last N."),
                  limitations="Only two full original verdicts are stored locally. The earlier 28-case gate "
                              "result applies to its recorded source hash. Pixel checks on the final gate "
                              "have separate synthetic positive/negative controls in test_critic_grounding.py.")
    (HERE/"critic-local.json").write_text(json.dumps(report,indent=2)+"\n", encoding="utf-8")
    print(details)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wz7", action="store_true", help="Read the pinned WZ7 archive to replay all 28 verdicts.")
    if parser.parse_args().wz7:
        replay28()
    else:
        local()
