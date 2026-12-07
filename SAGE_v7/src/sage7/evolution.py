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
    episode_status: str | None = None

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
        return cls.from_records(run, grade)

    @classmethod
    def from_records(cls, run, grade):
        if grade.get("run_id") != run["run_id"] or grade.get("task_id") != run["task_id"]:
            raise ValueError("grade does not belong to this run")
        if (grade.get("status", "graded") != "graded" or grade.get("cleaned", True) is not True
                or grade.get("cleanup_errors") or grade.get("wz7_cleanup_verified", True) is not True):
            raise ValueError("failed grade or cleanup")
        status = run["status"]
        tokens = run.get("project_tokens", run.get("tokens"))
        if grade.get("episode_status", status) != status or grade.get("project_tokens", tokens) != tokens:
            raise ValueError("grade and result disagree on episode status or project usage")
        return cls(run["task_id"], run["split"], run["graph_id"], run["comparison_key"], grade["score"],
                   tokens, tuple((event, tuple(path)) for event, path in run["paths"]),
                   run["role_calls"], run["detail"], status)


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
    # schedule() records a path at entry. A different number of trips through an
    # unchanged route says nothing about whether the proposed rewrite was used.
    rewritten = {event: tuple(path) for event, path in child.to_dict().items()
                 if tuple(path) != getattr(parent, event)}
    changed = sorted(k for k in new if any(event in rewritten and tuple(path) == rewritten[event]
                                            for event, path in new[k].paths))
    scores = [math.fsum(r.score for r in group.values()) for group in (old, new)]
    successes = [sum(r.score == 1 for r in group.values()) for group in (old, new)]
    tokens = [sum(r.tokens for r in group.values()) for group in (old, new)]
    # An early protocol exit can leave the desktop in a state the official
    # grader accepts. Its score counts, but its curtailed cost is ambiguous.
    terminal = {"verified", "infeasible"}
    comparable = {k for k in changed if old[k].episode_status in terminal and new[k].episode_status in terminal}
    usable_saving = sum(old[k].tokens - new[k].tokens for k in comparable)
    usable_saving -= sum(max(0, new[k].tokens - old[k].tokens) for k in old.keys() - comparable)
    changed_scores = [math.fsum(group[k].score for k in changed) for group in (old, new)]
    changed_full = [sum(group[k].score == 1 for k in changed) for group in (old, new)]
    quality_gain = ((scores[1] > scores[0] or successes[1] > successes[0]) and
                    (changed_scores[1] > changed_scores[0] or changed_full[1] > changed_full[0]))
    if not changed:
        reason = "changed_route_not_observed"
    elif any(after < before for before, after in (scores, successes, changed_scores, changed_full)):
        reason = "quality_regression"
    elif quality_gain:
        reason = "official_quality_gain"
    elif usable_saving > 0:
        reason = "comparable_token_saving"
    else:
        reason = "no_supported_gain"
    return dict(approved=reason in {"official_quality_gain", "comparable_token_saving"}, reason=reason,
                changed_tasks=changed, scores=scores, successes=successes, tokens=tokens,
                comparable_cost_tasks=sorted(comparable), supported_net_token_saving=usable_saving)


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
