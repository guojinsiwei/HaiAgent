"""Offline v9/v10 Solver evidence using local audited counts and optional original archives."""
import argparse
import ast
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys

from PIL import Image

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[1]
sys.path[:0] = [str(HERE.parent / "src"), str(WORK / "SAGE_v9/src")]
from sage9 import actions as old
from sage10 import actions as new


def primary_equivalence():
    """Compare executable parser sources after resolving a single hoisted set literal."""
    class ResolveSet(ast.NodeTransformer):
        def __init__(self, literals):
            self.literals = literals

        def visit_Set(self, node):
            return ast.Set(elts=sorted(node.elts, key=ast.dump))

        def visit_Name(self, node):
            return self.visit(self.literals[node.id]) if node.id == "_BARE_GUI_CALLS" else node

    def nodes(module):
        source = ast.parse(Path(module.__file__).read_bytes())
        literals = {line.targets[0].id: line.value for line in source.body if isinstance(line, ast.Assign)
                    and isinstance(line.targets[0], ast.Name)}
        normalize = ResolveSet(literals)
        names = {"parse_sequence", "parse", "action_json", "normalize", "validate", "keys",
                 "Action", "FIELDS", "MODIFIABLE"}
        selected = {}
        for line in source.body:
            name = line.name if isinstance(line, (ast.ClassDef, ast.FunctionDef)) else (
                line.targets[0].id if isinstance(line, ast.Assign) and isinstance(line.targets[0], ast.Name) else "")
            if name in names:
                selected[name] = ast.dump(normalize.visit(line), include_attributes=False)
        assert selected.keys() == names
        return selected

    a, b = nodes(old), nodes(new)
    assert a == b
    import inspect
    assert inspect.getsource(new.unique_object) == inspect.getsource(old.unique_object)
    return sorted(set(a) | {"unique_object"})


def decode(fn, text, frame, **kwargs):
    try:
        return fn(text, frame, **kwargs)
    except ValueError:
        return None


def representative_actions(kinds):
    """Each action category found in the local receipt gets an explicit synthetic proposal."""
    literal = {"click": "pyautogui.click(3, 5)", "right_click": "pyautogui.rightClick(3, 5)",
               "double_click": "pyautogui.doubleClick(3, 5)", "triple_click": "pyautogui.tripleClick(3, 5)",
               "scroll": "pyautogui.scroll(-2)", "hotkey": "pyautogui.hotkey('ctrl', 's')",
               "wait": "computer.wait(seconds=2)", "done": "computer.terminate(status='success',answer='ready')"}
    assert set(kinds) == literal.keys()
    buf = BytesIO()
    Image.new("1", (32, 32)).save(buf, format="PNG")
    frame = buf.getvalue()
    evidence = []
    for kind, statement in sorted(literal.items()):
        text = "The control is visible.\n```python\n" + statement + "\n```"
        previous = decode(old.single_action_retry, text, frame)
        current = new.single_action_retry(text, frame)
        reference, = old.parse_sequence(text, frame, extended=True)
        assert previous is None and current.kind == kind and asdict(reference) == asdict(current)
        evidence.append(dict(kind=kind, synthetic_action=asdict(current), archived_kind_frequency=kinds[kind]))
    return evidence


def run_original_archive(archive, shared_gui_dir, final, paired, cases):
    """Only local files are used. Verify each input against its pre-existing pinned digest."""
    import importlib.util
    guard = shared_gui_dir / "shared_gui.py"
    expected = json.loads((WORK / "SAGE_v9/audit/reaudit/protocol.json").read_bytes())["shared_gui_sha256"]
    assert sha256(guard.read_bytes()).hexdigest() == expected
    spec = importlib.util.spec_from_file_location("pinned_shared_gui", guard)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for package in ("sage9", "sage10"):
        module.install_action_validation(package=package)
    sizes, rows = {}, []
    for grade in final["rows"]:
        task = grade["task"]
        folder = archive / "test" / task / grade["attempt"]
        raw = (folder / "events.jsonl").read_bytes()
        assert sha256((folder / "grade.json").read_bytes()).hexdigest() == grade["grade_sha256"]
        assert sha256(raw).hexdigest() == paired[task]["v8"]["events_sha256"]
        events = list(map(json.loads, raw.splitlines()))
        reqs = {e["number"]: e for e in events if e["event"] == "request" and e["role"] == "solver"}
        seconds = {e["second"] for e in cases[task]["second_proposals"]}
        counts, retry = Counter(), []
        for e in events:
            if e["event"] != "reply" or e["role"] != "solver":
                continue
            req = reqs[e["number"]]
            with Image.open(folder / (req["frames"][0] + ".png")) as img:
                size = img.size
            if size not in sizes:
                out = BytesIO()
                Image.new("1", size).save(out, format="PNG")
                sizes[size] = out.getvalue()
            text, frame = e["text"] if e["finish"] == "stop" else "", sizes[size]
            before = decode(old.parse_sequence, text, frame, extended=True)
            after = decode(new.parse_sequence, text, frame, extended=True)
            assert (before is None) == (after is None)
            if before is not None:
                assert [asdict(x) for x in before] == [asdict(x) for x in after]
            counts["ordinary_replies"] += 1
            counts["ordinary_accepted_identically"] += int(before is not None)
            if e["number"] in seconds:
                v9 = decode(old.single_action_retry, text, frame)
                v10 = decode(new.single_action_retry, text, frame)
                if v10 is not None:
                    assert before and [asdict(x) for x in before] == [asdict(v10)]
                retry.append(dict(number=e["number"], v9=v9.kind if v9 else None, v10=v10.kind if v10 else None))
        assert {x["number"] for x in retry} == seconds
        rows.append(dict(task_id=task, counts=counts, retries=retry))
    return rows


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--archive", type=Path, help="Locally mounted original v8 campaign root")
    args.add_argument("--shared-gui-dir", type=Path, help="Local pinned WZ7 validator directory")
    options = args.parse_args()
    if (options.archive is None) != (options.shared_gui_dir is None):
        args.error("Both --archive and --shared-gui-dir are needed to replay original replies")
    receipts = WORK / "SAGE_v9/audit"
    protocol_bytes = (receipts / "reaudit/protocol.json").read_bytes()
    initial = json.loads((receipts / "action-replay.json").read_bytes())
    cases = {r["task"]: r for r in json.loads(protocol_bytes)["rows"]}
    second = [e for r in cases.values() for e in r["second_proposals"]]
    shapes = Counter(e["v8_sequence_shape"] for e in second if e["one_fenced_literal_python"])
    kinds = Counter(e["v8_action_kinds"][0] for e in second if e["one_fenced_literal_python"])
    assert len(second) == 59 and shapes == {"terminal_claim": 3, "one_gui_action": 30}
    counts = initial["counts"]
    modules = primary_equivalence()
    report = dict(source_sha256={m.__name__:sha256(Path(m.__file__).read_bytes()).hexdigest() for m in (old, new)},
                  v9_protocol_receipt_sha256=sha256(protocol_bytes).hexdigest(),
                  v9_historical_ordinary=dict(replies=counts["solver_replies"],
                      accepted=counts["previously_accepted_identical"] + counts["newly_accepted"],
                      rejected=counts["rejected_by_both"]),
                  unchanged_ordinary_parser_definitions=modules,
                  v9_historical_second=dict(replies=len(second), v9_accepted=sum(x["v9_strict_direct"] for x in second),
                      one_fenced_literal_python_shapes=dict(shapes)),
                  v10_synthetic_categories=representative_actions(kinds),
                  v10_original_replies_replayed=options.archive is not None)
    if options.archive:
        final = json.loads((WORK / "SAGE_v8/runs/wz7-frozen66-20261206/final-results.json").read_bytes())
        paired = {r["task_id"]:r for r in json.loads((receipts/"paired-trajectory-audit.json").read_bytes())["rows"]}
        measured = run_original_archive(options.archive, options.shared_gui_dir, final, paired, cases)
        report["v10_archive_rows"] = measured
        report["v10_accepted_second"] = sum(x["v10"] is not None for r in measured for x in r["retries"])
    (HERE/"solver-replay.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k!="v10_archive_rows"}))


if __name__ == "__main__":
    main()
