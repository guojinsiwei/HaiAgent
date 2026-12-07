"""Model-proposed edge rewrites, paired validation and immutable publication."""
from dataclasses import asdict, dataclass
import json
import math
import os
from pathlib import Path
import tempfile

from .core import Graph, Settings, object_reply


@dataclass(frozen=True)
class Trial:
    task_id: str
    split: str
    graph_id: str
    comparison_key: str
    score: float | None
    tokens: int | None
    paths: tuple
    role_calls: dict
    detail: str = ""

    def __post_init__(self):
        if not all(isinstance(x, str) and x for x in (self.task_id, self.graph_id, self.comparison_key)):
            raise ValueError("missing trial identities")
        if self.split not in {"train", "validation", "test"}:
            raise ValueError("invalid split")
        if self.score is not None and (type(self.score) not in (float, int) or
                                      not math.isfinite(self.score) or not 0 <= self.score <= 1):
            raise ValueError("invalid official score")
        if self.tokens is not None and (type(self.tokens) is not int or self.tokens < 0):
            raise ValueError("invalid token usage")

    @classmethod
    def from_run(cls, directory, grade):
        run = json.loads((Path(directory) / "result.json").read_text(encoding="utf-8"))
        if grade.get("run_id") != run["run_id"] or grade.get("task_id") != run["task_id"]:
            raise ValueError("grade does not belong to this run")
        return cls(run["task_id"], run["split"], run["graph_id"], run["comparison_key"], grade["score"],
                   run.get("project_tokens", run["tokens"]), tuple((event, tuple(path)) for event, path in run["paths"]),
                   run["role_calls"], run["detail"])


def index(rows, split, graph):
    output = {}
    for row in rows:
        if row.split != split or row.graph_id != graph.identity or row.task_id in output:
            raise ValueError("wrong split, graph or duplicate task")
        if row.score is None or row.tokens is None:
            raise ValueError("complete benchmark grade and usage required")
        output[row.task_id] = row
    if not output:
        raise ValueError("empty trial set")
    return output


def publish(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    fd, name = tempfile.mkstemp(dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        try:
            if os.name == "nt":
                temp.rename(path)
            else:
                os.link(temp, path)
        except FileExistsError:
            if path.read_bytes() != data:
                raise
    finally:
        temp.unlink(missing_ok=True)


def assess(parent, child, training_ids, baseline, candidates):
    old, new = index(baseline, "validation", parent), index(candidates, "validation", child)
    if old.keys() != new.keys() or old.keys() & set(training_ids):
        raise ValueError("validation must be paired and disjoint from training")
    if any(old[k].comparison_key != new[k].comparison_key for k in old):
        raise ValueError("model, environment or task version mismatch")
    changed = [k for k in old if old[k].paths != new[k].paths]
    scores = [math.fsum(r.score for r in group.values()) for group in (old, new)]
    successes = [sum(r.score == 1 for r in group.values()) for group in (old, new)]
    tokens = [sum(r.tokens for r in group.values()) for group in (old, new)]
    approved = bool(changed) and scores[1] >= scores[0] and successes[1] >= successes[0] and (
        scores[1] > scores[0] or successes[1] > successes[0] or tokens[1] < tokens[0])
    return dict(approved=approved, changed_tasks=changed, scores=scores, successes=successes, tokens=tokens)


def evolve(parent, training, validation_ids, model, screenshot, evaluate, out, *, settings=None):
    """evaluate(task_id, graph) must run a fresh officially graded validation episode."""
    settings = settings or Settings()
    if getattr(model, "settings", settings) != settings:
        raise ValueError("learning model settings differ")
    rows = index(training, "train", parent)
    ids = list(validation_ids)
    if not ids or len(ids) != len(set(ids)) or set(ids) & rows.keys():
        raise ValueError("validation must have distinct IDs outside training")
    destination = Path(out)
    destination.mkdir(parents=True, exist_ok=False)
    publish(destination / "intent.json", {"parent": parent.to_dict(), "training_ids": sorted(rows), "validation_ids": ids})
    state = {"graph": parent.to_dict(), "training": [asdict(r) for r in rows.values()],
             "instruction": "Return JSON {graph:{begin:[...],advance:[...],recover:[...],finish:[...]},"
             "reason:string}. Five permanent roles are converter/planner/solver/monitor/critic. "
             "begin starts with converter, optionally planner, then solver. advance/recover contain "
             "monitor, optionally planner in either order, then solver. finish is [critic]. "
             "Change edges or order while retaining all five roles. Success takes priority over cost."}
    reply = model.complete("evolution", state, [("Training evidence screen", screenshot)])
    publish(destination / "proposal-reply.json", asdict(reply))
    if reply.finish != "stop" or reply.input_tokens is None or reply.output_tokens is None:
        raise ValueError("proposal response or usage incomplete")
    value = object_reply(reply.text)
    if set(value) != {"graph", "reason"} or not isinstance(value["reason"], str) or not value["reason"].strip():
        raise ValueError("invalid graph proposal")
    child = Graph.from_dict(value["graph"])
    if child == parent:
        raise ValueError("proposal did not change the graph")
    publish(destination / "proposal.json", value)
    trials = []
    for label, graph in (("parent", parent), ("candidate", child)):
        group = []
        for number, tid in enumerate(ids):
            publish(destination / f"{label}-{number}-pending.json", {"task": tid, "graph": graph.to_dict()})
            row = evaluate(tid, graph)
            if row.task_id != tid:
                raise ValueError("evaluator returned wrong task")
            publish(destination / f"{label}-{number}-result.json", asdict(row))
            group.append(row)
        trials.append(group)
    result = assess(parent, child, rows.keys(), *trials)
    publish(destination / "review.json", result)
    if result["approved"]:
        publish(destination / "approved.json", {**value, "parent": parent.to_dict(), "review": result})
    return result
