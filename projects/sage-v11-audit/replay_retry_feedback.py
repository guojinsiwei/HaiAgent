"""Project the feedback lifetime with the recorded validator outcomes and GUI actions fixed."""
from importlib import import_module
import inspect
from io import BytesIO
import json
from pathlib import Path
import sys
from unittest.mock import Mock, patch

from PIL import Image

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[1]


def transitions():
    import json
    from pathlib import Path

    root = Path("/data/share/lizh639/sage-v9-v10-wz7-paired30-20261206/v10/test")
    groups = []
    for parent in sorted(root.iterdir()):
        attempt = sorted(parent.glob("attempt-*"))[-1]
        assert json.loads((attempt / "grade.json").read_bytes())["status"] == "graded"
        current = None
        step = 0
        for line in (attempt / "events.jsonl").read_bytes().splitlines():
            event = json.loads(line)
            kind = event["event"]
            if kind == "effect":
                step += 1
            elif kind in ("invalid_action", "sequence_over_budget"):
                current = dict(task=parent.name, attempt=attempt.name, step=step,
                               kind=kind, error=event.get("reason"), proposed=event.get("proposed"),
                               request=event["source_request"], repaired=False, action=None, exposed=[])
                groups.append(current)
            elif current is not None:
                if kind == "repair_accepted" and current["action"] is None:
                    current["repaired"] = True
                elif kind == "dispatch" and current["action"] is None:
                    current["action"] = event["action"]
                elif kind == "request" and event["role"] in ("solver", "planner"):
                    note = event["state"].get("feedback", "")
                    correction = (note.endswith("Give one unambiguous next action for the current screen.")
                                  or note.endswith("Narration alone cannot be executed.")
                                  or "The whole sequence was withheld;" in note)
                    if step > current["step"] and correction:
                        current["exposed"].append(dict(role=event["role"], step=step, number=event["number"]))
                        assert note.startswith(current["error"] or "Your proposed sequence requires ")
                        current["observed_feedback"] = note
    return [g for g in groups if g["exposed"]]


def replay(version, record):
    runtime = import_module(f"sage{version}.runtime")
    actions = import_module(f"sage{version}.actions")
    core = import_module(f"sage{version}.core")
    gui_action = actions.Action(**record["action"])
    png = BytesIO()
    Image.new("RGB", (64, 64)).save(png, format="PNG")
    desktop = Mock(spec=["execute", "observe"])
    desktop.observe.return_value = png.getvalue()
    model = Mock(spec=["complete"])
    model.complete.return_value = core.Reply("recorded proposal", 0, 0)
    ep = runtime.Episode("Replay the recorded proposal correction", desktop, model, core.Graph(), core.Settings(), None)
    ep.observe()
    ep.result.actions = record["step"]
    ep.feedback = "Earlier route observation"
    # Hold the selected-action boundary fixed so that concurrent changes to the
    # parser do not appear as changes in the feedback carried to later requests.
    if record["kind"] == "sequence_over_budget":
        ordinary = [[gui_action] * record["proposed"], [gui_action]]
    else:
        ordinary = [ValueError(record["error"])]
    if record["repaired"]:
        ep.recovery = Mock()
        ep.recovery.repair.return_value = gui_action
    with patch.object(runtime, "parse_sequence", side_effect=ordinary), \
            patch.object(runtime, "single_action_retry", return_value=gui_action):
        assert ep.solve() == gui_action
    if not record["repaired"]:
        assert model.complete.call_args.args[1]["feedback"] == record["observed_feedback"]
    carried = []
    for request in record["exposed"]:
        ep.result.actions = request["step"]
        packet = ep.role_state(request["role"], ep.planning_state())
        if packet["feedback"] == record["observed_feedback"]:
            carried.append(request["number"])
    return carried


if __name__ == "__main__":
    sys.path[:0] = [str(WORK / "SAGE_v6/experiments"), str(WORK / "SAGE_v10/src"), str(WORK / "SAGE_v11/src")]
    from server_command import run
    inputs = json.loads(run("import json\n" + inspect.getsource(transitions) + "\nprint(json.dumps(transitions()))",
                            timeout=60))
    results = []
    for record in inputs:
        before = replay(10, record)
        after = replay(11, record)
        logged = [r["number"] for r in record["exposed"]]
        assert before == logged and not after
        results.append(dict(task=record["task"], attempt=record["attempt"], request=record["request"],
                            source=record["kind"], repaired=record["repaired"], step=record["step"],
                            observed=len(logged), v10=before, v11=after))
    summary = dict(affected_tasks=len({r["task"] for r in results}), transitions=len(results),
                   observed=sum(r["observed"] for r in results),
                   v10_replay=sum(len(r["v10"]) for r in results), v11_replay=sum(len(r["v11"]) for r in results))
    output = dict(summary=summary, scope="Conditional replay of known exposed requests with admission, repair and "
                  "actions fixed; no simulation of model decisions, GUI effects or task scores.", rows=results)
    (HERE / "retry-feedback-replay.json").write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(summary)
