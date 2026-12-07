"""Replay local v9 audit receipts against the v10 sequence-admission boundary."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from unittest.mock import Mock

from PIL import Image

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
ROOT = PROJECT.parent
sys.path.insert(0, str(PROJECT / "src"))
from sage10.core import Graph, Reply, Settings
from sage10.runtime import Episode
from sage10.session import Halt


def action_text(kind):
    # Contents stand in for redacted literals; batch length alone determines admission.
    return {"press": "pyautogui.press('tab')", "type": "pyautogui.write('example')",
            "hotkey": "pyautogui.hotkey('ctrl','s')"}[kind]


def exercise(proposal, previous_steps, cap, second=None):
    pixels = BytesIO()
    Image.new("RGB", (32, 32), "white").save(pixels, format="PNG")
    env, model = Mock(spec=["observe", "execute"]), Mock(spec=["complete"])
    env.observe.return_value = pixels.getvalue()
    model.complete.side_effect = [Reply(text, 0, 0) for text in (proposal, second or proposal)]
    episode = Episode("Finish the requested output", env, model, Graph(), Settings(max_actions=cap), None)
    episode.result.actions = previous_steps
    episode.observe()
    try:
        first = episode.solve()
        kinds = [a.kind for a in (first, *episode.pending)]
        status = "admitted"
    except Halt as stop:
        status, kinds = stop.status, []
        assert not episode.pending
    requests = [c.args for c in model.complete.call_args_list]
    assert len(requests) in (1, 2) and all(r[1]["remaining_gui_actions"] == cap - previous_steps for r in requests)
    if len(requests) == 2:
        assert requests[0][2] == requests[1][2] and "whole sequence was withheld" in requests[1][1]["feedback"]
    env.execute.assert_not_called()
    return status, kinds, len(requests)


def main():
    source = ROOT / "SAGE_v9/audit/reaudit/delivery.json"
    data = json.loads(source.read_bytes())
    originals = {sample["task"]: sample for sample in data["replayed_real_solver_proposals_on_stub_desktop"]}
    rows = []
    for row in data["rows"]:
        for batch in row["too_long"]:
            sample = originals.get(row["task"])
            kinds = (sample["executed"] + sample["limit_cancelled"]) if sample else ["press"] * batch["length"]
            assert len(kinds) == batch["length"] and row["cap"] - batch["step"] == batch["remaining"]
            raw = "\n".join(map(action_text, kinds))
            status, accepted, calls = exercise(raw, batch["step"], row["cap"])
            assert (status, accepted, calls) == ("unverified", [], 2)
            pop = "pyautogui.press('enter')"
            status, accepted, calls = exercise(raw, batch["step"], row["cap"], pop)
            assert (status, accepted, calls) == ("admitted", ["press"], 2)
            rows.append(dict(task=row["task"], historical_score=row["historical_score"], **batch,
                             historical_action_kinds_known=bool(sample), old_batch_first_action_released=False,
                             replacement_accepted=True))
    # Positive controls for every remaining budget observed in the affected tasks.
    fitting = 0
    for room in sorted({b["remaining"] for b in rows}):
        for length in sorted({1, room}):
            status, actions, calls = exercise("\n".join([action_text("press")] * length), 50-room, 50)
            assert (status, actions, calls) == ("admitted", ["press"]*length, 1)
            fitting += 1
    assert len(rows) == data["action_limit"]["with_cancelled_tail"] == 9
    counts = dict(batches_from_history=len(rows), fitting_positive_controls=fitting,
                  withheld_without_prefix=len(rows), bounded_same_frame_replacements=len(rows),
                  historical_full_among_affected=sum(r["historical_score"]==1 for r in rows))
    out = dict(scope="Uses recorded lengths and remaining budgets from every overflowing batch in 66 v8 tasks. "
               "Two examples also use the archived action-kind sequence. Arguments and the alternative one-step "
               "response are synthetic. Actual v10 solve() up to dispatch; no model/desktop or new score.",
               local_source_sha256=sha256(source.read_bytes()).hexdigest(), counts=counts, rows=rows)
    (HERE / "delivery-replay.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(counts)


if __name__ == "__main__":
    main()
