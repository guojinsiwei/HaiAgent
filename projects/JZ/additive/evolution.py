"""Independent task-memory and workflow learning for the minimal GUI agent.

No scheduler, model transport, or experiment is started by this module. Model
clients and evaluators must explicitly declare ``live: bool``. Proposed changes
are inert until paired execution on a predeclared validation manifest passes.
Validation examples are reusable development data, never the final heldout set.
"""
from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile
from typing import Callable

from .graph import execution_signature, initial_graph, validate_graph
from .client import check_model
from .memory import validate_lesson


class LearningStopped(RuntimeError):
    """Explicit caller stop; never convert it into an ordinary lane failure."""


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value) -> str:
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _live_guard(component, config: dict) -> str:
    live = getattr(component, "live", None)
    if type(live) is not bool:
        raise ValueError("client/evaluator must explicitly declare live: bool")
    if live and config.get("allow_live") is not True:
        raise ValueError("live calls are disabled; preparing code does not authorize experiments")
    return "live" if live else "offline"


def _features(config: dict) -> dict:
    features = config.get("features", {})
    names = ("exploration", "local_memory", "task_memory", "workflow_evolution")
    if any(type(features.get(name)) is not bool for name in names):
        raise ValueError("all four mechanism features must be explicit booleans")
    return {name: features[name] for name in names}


def _validation_manifest(config: dict) -> list[dict]:
    tasks = deepcopy(config.get("validation_tasks", []))
    if not isinstance(tasks, list):
        raise ValueError("validation_tasks must be a list")
    seen = set()
    heldout = set(config.get("heldout_task_ids", []))
    for task in tasks:
        if not isinstance(task, dict) or not isinstance(task.get("task_id"), str) or not task["task_id"]:
            raise ValueError("every validation task needs a nonempty task_id")
        if task.get("split") not in ("development", "validation"):
            raise ValueError("publication accepts development/validation tasks, never train/heldout")
        if task["task_id"] in seen or task["task_id"] in heldout:
            raise ValueError("validation IDs must be unique and disjoint from final heldout IDs")
        seen.add(task["task_id"])
    _json(tasks)
    return tasks


def _version(graph: dict, task: list, collaboration: list, training_ids: list[str]) -> dict:
    payload = {"graph": deepcopy(graph), "task_experiences": deepcopy(task),
               "collaboration_experiences": deepcopy(collaboration),
               "training_task_ids": sorted(set(training_ids))}
    return {"version_id": "v-" + _digest(payload), **payload}


def _merge(old: list[dict], additions: list[dict]) -> list[dict]:
    combined = deepcopy(old)
    for record in additions:
        identity = {key: record[key] for key in ("condition", "lesson", "avoid_when")}
        found = next((item for item in combined if all(item[key] == value for key, value in identity.items())), None)
        if found is None:
            combined.append(deepcopy(record))
            continue
        sources = {source["task_id"]: set(source["steps"]) for source in found["sources"]}
        for source in record["sources"]:
            sources.setdefault(source["task_id"], set()).update(source["steps"])
        found["sources"] = [{"task_id": task_id, "steps": sorted(steps)}
                            for task_id, steps in sorted(sources.items())]
    return combined


class Registry:
    """One durable registry per arm; active snapshots are immutable copies.

    A portable exclusive-write lock rejects concurrent writers instead of
    overwriting their work. Lock files are never silently removed as stale.
    ``current`` and ``active`` are interchangeable reader APIs.
    """
    def __init__(self, directory, config: dict):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / "registry.json"
        self.config = deepcopy(config)
        features = _features(config)
        graph = validate_graph(config.get("graph", initial_graph()))
        manifest = _validation_manifest(config)
        identity = {"arm": config.get("arm"), "features": features, "graph": graph,
                    "model": config.get("model"), "validation_tasks": manifest,
                    "heldout_task_ids": sorted(config.get("heldout_task_ids", [])),
                    "task_manifest": config.get("task_manifest", []),
                    "allow_live": config.get("allow_live", False),
                    "limits": config.get("limits"), "reasoning_effort": config.get("reasoning_effort")}
        if 'design' in config:identity['design']=config['design']
        self.identity = _digest(identity)
        with self._locked():
            if self.path.exists():
                self._read()
            else:
                first = _version(graph, [], [], [])
                self._write({"schema_version": 1, "config_identity": self.identity,
                             "identity": identity, "active_version_id": first["version_id"],
                             "versions": {first["version_id"]: first}, "candidates": {},
                             "training_trajectories": {}, "history": []})

    @contextmanager
    def _locked(self):
        lock = self.directory / ".registry-write.lock"
        try:
            descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError as exc:
            raise RuntimeError("registry has another writer; retry after that operation completes") from exc
        try:
            os.close(descriptor)
            yield
        finally:
            lock.unlink()

    def _read(self) -> dict:
        state = json.loads(self.path.read_text(encoding="utf-8"))
        if state.get("schema_version") != 1 or state.get("config_identity") != self.identity:
            raise ValueError("registry belongs to a different arm/configuration/validation manifest")
        active = state["versions"][state["active_version_id"]]
        expected = _version(active["graph"], active["task_experiences"],
                            active["collaboration_experiences"], active["training_task_ids"])
        if active != expected:
            raise ValueError("active version content hash does not match")
        return state

    def _write(self, state: dict):
        descriptor, temporary = tempfile.mkstemp(prefix=".registry-", suffix=".json", dir=self.directory)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                stream.write(_json(state))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def current(self) -> dict:
        state = self._read()
        return deepcopy(state["versions"][state["active_version_id"]])

    active = current

    def candidates(self) -> list[dict]:
        return deepcopy(list(self._read()["candidates"].values()))

    def history(self) -> list[dict]:
        return deepcopy(self._read()["history"])

    def _event(self, event: dict):
        with self._locked():
            state = self._read()
            state["history"].append(deepcopy(event))
            self._write(state)

    def _add_training(self, trajectories: list[dict]) -> dict:
        if not isinstance(trajectories, list) or not trajectories:
            raise ValueError("learning requires completed training trajectories")
        with self._locked():
            state = self._read()
            excluded = {task["task_id"] for task in state["identity"]["validation_tasks"]}
            excluded.update(state["identity"]["heldout_task_ids"])
            frozen = {row["task_id"]: row for row in state["identity"]["task_manifest"]
                      if row["split"] == "train"}
            additions = {}
            for trajectory in trajectories:
                if not isinstance(trajectory, dict):
                    raise ValueError("training trajectory must be an object")
                task_id = trajectory.get("task_id")
                if not isinstance(task_id, str) or not task_id or task_id in excluded:
                    raise ValueError("training task IDs must be nonempty and disjoint from evaluation")
                if trajectory.get("split") != "train" or trajectory.get("completed") is not True:
                    raise ValueError("learning only consumes completed episodes with split=train")
                if state["identity"]["task_manifest"] and (
                    task_id not in frozen or trajectory.get("task_sha256") != frozen[task_id]["task_sha256"]
                ):
                    raise ValueError("training trajectory differs from the frozen task manifest")
                transitions = trajectory.get("transitions")
                if not isinstance(transitions, list):
                    raise ValueError("transitions must be a list")
                steps = [transition.get("step") for transition in transitions if isinstance(transition, dict)]
                if (len(steps) != len(transitions) or len(set(steps)) != len(steps)
                        or any(type(step) is not int or step < 0 for step in steps)):
                    raise ValueError("transitions need unique nonnegative integer step IDs")
                _json(trajectory)
                previous = additions.get(task_id, state["training_trajectories"].get(task_id))
                if previous is not None and previous != trajectory:
                    raise ValueError("training task ID already has different immutable evidence")
                additions[task_id] = deepcopy(trajectory)
            state["training_trajectories"].update(additions)
            self._write(state)
            return state


class LearningFunction:
    """Generate independent candidates, then explicitly validate and publish.

    Model reply schema (records use sources=[{task_id, steps}]):
      learn_task: {decision:'propose', task_experiences:[record, ...]}
      learn_workflow: {decision:'propose', collaboration_experiences:[...], graph:{...}}
    Either can return {decision:'no_change', reason:'...'}.

    Evaluator signature: evaluator(task_spec, version_snapshot) ->
      {task_id, version_id, completed:True, score:0..1, cost:>=0,
       engineering_error:False}. No externally supplied promotion decision is
    accepted. Validation executes both versions and checks every paired result.
    """
    def __init__(self, config: dict, registry: Registry, client, stop_requested: Callable[[], bool] | None = None):
        self.config = deepcopy(config)
        self.features = _features(config)
        self.registry = registry
        if registry.config != config:
            raise ValueError("learning configuration must match the registry")
        self.client = client
        self.mode = _live_guard(client, config)
        if self.mode == "live":
            check_model(config, client)
        self.stop_requested = stop_requested or (lambda: False)

    def _check_stop(self):
        if self.stop_requested():
            raise LearningStopped("learning/evaluation stopped by caller; active version preserved")

    def _records(self, records, histories: dict) -> list[dict]:
        if not isinstance(records, list) or not records:
            raise ValueError("proposal requires nonempty source-grounded experience records")
        checked = []
        for record in records:
            lesson = validate_lesson(record)
            sources = record.get("sources")
            if not isinstance(sources, list) or not sources:
                raise ValueError("experience requires task/step provenance")
            combined = {}
            for source in sources:
                if not isinstance(source, dict) or source.get("task_id") not in histories:
                    raise ValueError("experience references an unknown training task")
                task_id, steps = source["task_id"], source.get("steps")
                accepted = {item["step"] for item in histories[task_id]["transitions"]}
                if (not isinstance(steps, list) or not steps
                        or any(type(step) is not int or step not in accepted for step in steps)):
                    raise ValueError("experience references a missing transition")
                combined.setdefault(task_id, set()).update(steps)
            checked.append({**lesson, "sources": [{"task_id": task, "steps": sorted(steps)}
                                                    for task, steps in sorted(combined.items())]})
        return checked

    def learn(self, trajectories: list[dict]) -> dict:
        self._check_stop()
        if not (self.features["task_memory"] or self.features["workflow_evolution"]):
            return {"parent_version_id": self.registry.current()["version_id"], "lanes": {}, "status": "disabled"}
        state = self.registry._add_training(trajectories)
        parent = deepcopy(state["versions"][state["active_version_id"]])
        histories = deepcopy(state["training_trajectories"])
        # Freeze before either lane runs. The workflow lane never sees outputs
        # from the same batch's task-memory model call.
        pending = [{"candidate_id": candidate["candidate_id"], "status": candidate["status"],
                    "parent_version_id": candidate["parent_version_id"],
                    "experiences": deepcopy(candidate["new_experiences"])}
                   for candidate in state["candidates"].values()
                   if candidate["lane"] == "workflow" and candidate["status"] != "published"]
        batch = {trajectory["task_id"]: deepcopy(trajectory) for trajectory in trajectories}
        index = [{"task_id": task_id, "instruction": str(trajectory.get("instruction", ""))[:200],
                  "steps": len(trajectory["transitions"]), "sha256": _digest(trajectory),
                  "feedback_excerpt": " | ".join(str(step.get("feedback", ""))
                                                  for step in trajectory["transitions"])[:400]}
                 for task_id, trajectory in histories.items()]
        result = {"parent_version_id": parent["version_id"], "lanes": {}}
        for lane, feature in (("task", "task_memory"), ("workflow", "workflow_evolution")):
            if not self.features[feature]:
                continue
            payload = {"lane": lane, "parent_version_id": parent["version_id"],
                       "new_task_ids": [trajectory["task_id"] for trajectory in trajectories],
                       "training_trajectories": batch, "history_index": index,
                       "published_experiences": parent["task_experiences" if lane == "task" else "collaboration_experiences"]}
            if lane == "workflow":
                payload.update(graph=parent["graph"], unvalidated_hypotheses=pending,
                               graph_schema={"keys": ["entry", "max_visits", "nodes"],
                                             "node_keys": ["id", "role", "when", "next"],
                                             "roles": ["converter", "monitor", "planner", "remember", "solver"],
                                             "when": ["always", "has_transition", "needs_plan", "stalled"],
                                             "constraints": "acyclic, all nodes reachable; exactly one unconditional terminal solver"})
                if self.config.get('design')=='solver_seed_v1':
                    payload.update(starting_workflow='Solver only; no mandatory helper roles',
                        role_permissions=deepcopy(self.features),
                        inline_capabilities={'semantic_route':self.features['exploration'],
                                             'task_local_experience':self.features['local_memory']},
                        evolution_objective='Add, remove or reorder allowed role nodes and change their predicates '
                            'only when raw trajectory evidence supports a useful change. A missing planner or '
                            'monitor may be diagnosed from Solver failures; their prior invocation is not required. '
                            'Do not add every role by default. Account for inline capabilities and extra model cost.')
            instruction = ("Return JSON only. Learn from the supplied completed training trajectories; "
                           "Use official_score when present as the final graded outcome; a missing score is unknown. "
                           "do not fabricate steps. Records contain condition, lesson, avoid_when, "
                           "sources:[{task_id,steps}]. Return decision=no_change with reason if unsupported. "
                           "Only cite source steps present in displayed full training_trajectories. "
                           "Use history_index to find relevant prior episodes. You may return "
                           "{decision:'retrieve',task_ids:[...]} to inspect their full raw trajectories, "
                           "at most two retrieval round trips before proposing or abstaining. "
                           "Otherwise decision=propose. " +
                           ("Include task_experiences only. Workflow and collaboration edits are forbidden."
                            if lane == "task" else
                            "Include collaboration_experiences and an executable complete graph matching graph_schema. "
                            "Improve agent invocation/hand-off when evidence supports it. Task experiences are forbidden. "
                            "Historical hypotheses remain unvalidated and must be checked against raw source steps."))
            try:
                messages = [{"role": "system", "content": instruction},
                            {"role": "user", "content": _json(payload)}]
                displayed = deepcopy(batch)
                retrievals = []
                while True:
                    self._check_stop()
                    response = self.client.complete("learn_" + lane, deepcopy(messages))
                    self._check_stop()
                    if not isinstance(response, dict) or response.get("decision") != "retrieve":
                        break
                    task_ids = response.get("task_ids")
                    if (len(retrievals) >= 2 or not isinstance(task_ids, list) or not task_ids
                            or any(not isinstance(task_id, str) or task_id not in histories or task_id in displayed
                                   for task_id in task_ids) or len(set(task_ids)) != len(task_ids)):
                        raise ValueError("history retrieval requires new same-arm training IDs, within two round trips")
                    retrieved = {task_id: deepcopy(histories[task_id]) for task_id in task_ids}
                    displayed.update(retrieved)
                    retrievals.append(task_ids)
                    self.registry._event({"event": "history_retrieved", "lane": lane,
                                          "parent_version_id": parent["version_id"], "round": len(retrievals),
                                          "task_ids": task_ids, "sha256": {key: _digest(value) for key, value in retrieved.items()}})
                    messages.extend([{"role": "assistant", "content": _json(response)},
                                     {"role": "user", "content": _json({"training_trajectories": retrieved,
                                                                          "retrieval_rounds_remaining": 2 - len(retrievals)})}])
                lane_result = self._propose(lane, parent, displayed, response, exposed_task_ids=list(histories))
                lane_result["history_retrievals"] = retrievals
            except LearningStopped:
                self.registry._event({"event": "learning_stopped", "lane": lane,
                                      "parent_version_id": parent["version_id"]})
                raise
            except Exception as exc:
                lane_result = {"status": "failed", "error_type": type(exc).__name__, "error": str(exc)}
                self.registry._event({"event": "learning_failed", "lane": lane,
                                      "parent_version_id": parent["version_id"], **lane_result})
            result["lanes"][lane] = lane_result
        return result

    def _propose(self, lane: str, parent: dict, histories: dict, response, exposed_task_ids: list[str] | None = None) -> dict:
        if not isinstance(response, dict) or response.get("decision") not in ("propose", "no_change"):
            raise ValueError("model must explicitly return propose or no_change")
        forbidden = ("graph", "collaboration_experiences") if lane == "task" else ("task_experiences",)
        if any(key in response for key in forbidden):
            raise ValueError("proposal edits a different learning lane")
        if response["decision"] == "no_change":
            if response.get("task_experiences") or response.get("collaboration_experiences") or response.get("graph"):
                raise ValueError("no_change cannot carry changes")
            self.registry._event({"event": "no_change", "lane": lane, "mode": self.mode,
                                  "parent_version_id": parent["version_id"], "reason": str(response.get("reason", ""))})
            return {"status": "no_change"}
        key = "task_experiences" if lane == "task" else "collaboration_experiences"
        records = self._records(response.get(key), histories)
        graph = parent["graph"] if lane == "task" else validate_graph(response.get("graph", parent["graph"]))
        next_task = _merge(parent["task_experiences"], records) if lane == "task" else parent["task_experiences"]
        next_collab = _merge(parent["collaboration_experiences"], records) if lane == "workflow" else parent["collaboration_experiences"]
        source_tasks = {source["task_id"] for record in records for source in record["sources"]}
        # Even an index excerpt is training exposure. Full raw trajectories are
        # separately tracked because only those can ground direct step citations.
        exposed = sorted(set(exposed_task_ids if exposed_task_ids is not None else histories))
        proposed = _version(graph, next_task, next_collab, parent["training_task_ids"] + exposed)
        runtime_changed = (next_task != parent["task_experiences"] if lane == "task" else
                           execution_signature(graph) != execution_signature(parent["graph"]))
        candidate = {"lane": lane, "parent_version_id": parent["version_id"], "version": proposed,
                     "new_experiences": records, "mode": self.mode, "status": "proposed" if runtime_changed else "no_runtime_change",
                     "training_task_ids": exposed, "displayed_task_ids": sorted(histories),
                     "source_task_ids": sorted(source_tasks), "evaluations": []}
        candidate_id = "c-" + _digest({key: candidate[key] for key in
                                     ("lane", "parent_version_id", "version", "new_experiences", "mode")})
        candidate["candidate_id"] = candidate_id
        with self.registry._locked():
            state = self.registry._read()
            if candidate_id not in state["candidates"]:
                state["candidates"][candidate_id] = candidate
                state["history"].append({"event": "candidate_created", "candidate_id": candidate_id,
                                         "lane": lane, "status": candidate["status"]})
                self.registry._write(state)
            else:
                candidate = state["candidates"][candidate_id]
        return {"status": candidate["status"], "candidate_id": candidate_id,
                "version_id": proposed["version_id"]}

    @staticmethod
    def _checked_outcome(outcome, task: dict, version: dict) -> dict:
        if not isinstance(outcome, dict):
            raise ValueError("evaluator must return execution evidence, not a promotion boolean")
        if outcome.get("task_id") != task["task_id"] or outcome.get("version_id") != version["version_id"]:
            raise ValueError("evaluation outcome task/version binding mismatch")
        if outcome.get("completed") is not True or outcome.get("engineering_error") is not False:
            raise ValueError("incomplete or engineering-failed evaluation cannot support publication")
        for key in ("score", "cost"):
            value = outcome.get(key)
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError("evaluation score and cost must be finite nonnegative numbers")
        if outcome["score"] > 1:
            raise ValueError("evaluation score must be between 0 and 1")
        _json(outcome)
        return deepcopy(outcome)

    def evaluate(self, candidate_id: str, evaluator: Callable) -> dict:
        self._check_stop()
        mode = _live_guard(evaluator, self.config)
        if self.config.get("allow_live"):
            from .experiment import EpisodeEvaluator
            if not isinstance(evaluator, EpisodeEvaluator) or mode != "live" or self.mode != "live":
                raise ValueError("live publication requires live learning and paired episode evidence")
        if getattr(evaluator, "config", self.config) != self.config:
            raise ValueError("evaluator configuration must match the learning configuration")
        state = self.registry._read()
        if candidate_id not in state["candidates"]:
            raise ValueError("unknown candidate")
        candidate = deepcopy(state["candidates"][candidate_id])
        if candidate["mode"] != self.mode:
            raise ValueError("candidate learning mode does not match this session")
        if candidate["status"] == "published":
            return {"status": "already_published", "version_id": candidate["version"]["version_id"]}
        if candidate["status"] == "no_runtime_change":
            return {"status": "no_runtime_change"}
        if candidate["parent_version_id"] != state["active_version_id"]:
            return {"status": "stale_parent", "candidate_id": candidate_id}
        tasks = state["identity"]["validation_tasks"]
        if {task["split"] for task in tasks} != {"development", "validation"}:
            return {"status": "blocked_validation", "reason": "predeclare both independent development and validation tasks"}
        parent = state["versions"][candidate["parent_version_id"]]
        report = {"mode": mode, "manifest_sha256": _digest(tasks), "pairs": []}
        stopped = False
        try:
            for task in tasks:
                self._check_stop()
                baseline = self._checked_outcome(evaluator(deepcopy(task), deepcopy(parent)), task, parent)
                pair = {"task_id": task["task_id"], "split": task["split"], "baseline": baseline}
                report["pairs"].append(pair)
                self._check_stop()
                changed = self._checked_outcome(evaluator(deepcopy(task), deepcopy(candidate["version"])), task, candidate["version"])
                pair["candidate"] = changed
                self._check_stop()
            pairs = report["pairs"]
            splits = {}
            for split in ("development", "validation"):
                members = [pair for pair in pairs if pair["split"] == split]
                splits[split] = {"count": len(members),
                                 "baseline_mean": sum(pair["baseline"]["score"] for pair in members) / len(members),
                                 "candidate_mean": sum(pair["candidate"]["score"] for pair in members) / len(members)}
            regression = any(item["candidate_mean"] + 1e-12 < item["baseline_mean"] for item in splits.values())
            score_delta = sum(pair["candidate"]["score"] - pair["baseline"]["score"] for pair in pairs)
            cost_delta = sum(pair["candidate"]["cost"] - pair["baseline"]["cost"] for pair in pairs)
            improved = score_delta > 1e-12 or (abs(score_delta) <= 1e-12 and cost_delta < -1e-12)
            report.update(split_quality=splits, score_delta=score_delta, cost_delta=cost_delta,
                          status="passed" if not regression and improved else "rejected",
                          reason="quality_regression" if regression else ("improved" if improved else "no_measured_improvement"))
        except LearningStopped:
            stopped = True
            report.update(status="stopped", reason="caller_stop")
        except Exception as exc:
            report.update(status="evaluation_failed", error_type=type(exc).__name__, error=str(exc))
        with self.registry._locked():
            latest = self.registry._read()
            stored = latest["candidates"][candidate_id]
            if report["status"] == "passed" and latest["active_version_id"] != candidate["parent_version_id"]:
                report.update(status="stale_parent", reason="active version changed while evaluation ran")
            if report["status"] == "passed":
                version = candidate["version"]
                latest["versions"][version["version_id"]] = version
                latest["active_version_id"] = version["version_id"]
                stored["status"] = "published"
                report["status"] = "published"
                report["version_id"] = version["version_id"]
            stored["evaluations"].append(report)
            latest["history"].append({"event": "candidate_evaluated", "candidate_id": candidate_id,
                                      "status": report["status"], "mode": mode})
            self.registry._write(latest)
        if stopped:
            raise LearningStopped("evaluation stopped; partial execution evidence retained")
        return deepcopy(report)

    def rebase(self, candidate_id: str) -> dict:
        """Preserve a sibling lane's publication, requiring fresh paired checks.

        This is explicit and deterministic. A candidate whose own lane changed
        meanwhile is retained as evidence and cannot overwrite that change.
        No evaluation result is copied to the new parent-bound candidate.
        """
        self._check_stop()
        state = self.registry._read()
        if candidate_id not in state["candidates"]:
            raise ValueError("unknown candidate")
        candidate = state["candidates"][candidate_id]
        current = state["versions"][state["active_version_id"]]
        original = state["versions"][candidate["parent_version_id"]]
        if candidate["status"] == "published":
            return {"status": "already_published", "candidate_id": candidate_id}
        if current["version_id"] == original["version_id"]:
            return {"status": candidate["status"], "candidate_id": candidate_id}
        lane = candidate["lane"]
        unchanged = (current["task_experiences"] == original["task_experiences"] if lane == "task" else
                     (current["graph"] == original["graph"] and
                      current["collaboration_experiences"] == original["collaboration_experiences"]))
        if not unchanged:
            self.registry._event({"event": "rebase_conflict", "candidate_id": candidate_id,
                                  "current_version_id": current["version_id"]})
            return {"status": "rebase_conflict", "candidate_id": candidate_id}
        key = "task_experiences" if lane == "task" else "collaboration_experiences"
        response = {"decision": "propose", key: candidate["new_experiences"]}
        if lane == "workflow":
            response["graph"] = candidate["version"]["graph"]
        displayed = {task_id: state["training_trajectories"][task_id] for task_id in candidate["displayed_task_ids"]}
        rebased = self._propose(lane, current, displayed, response, exposed_task_ids=candidate["training_task_ids"])
        self.registry._event({"event": "candidate_rebased", "original_candidate_id": candidate_id,
                              "candidate_id": rebased["candidate_id"], "parent_version_id": current["version_id"]})
        return rebased
