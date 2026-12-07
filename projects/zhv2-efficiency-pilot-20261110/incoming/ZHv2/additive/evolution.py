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
from .proposal import normalize_proposal
from .prompting import prepare_messages


# ZH deliberately uses a small, predeclared release screen. Publication means
# provisional adoption for subsequent training; heldout benefit remains unproven.
ZH_RELEASE_POLICY = {
    "name": "zh_real_fragment_trial_v4", "development_pairs": 0,
    "validation_pairs": 0, "accept_equal_score": True, "cost_gate": False,
    "max_format_repairs": 4, "max_zero_start_retries": 1,
    "learning_every": 4, "failed_proposals": "durable_revision_queue",
}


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
    def __init__(self, config: dict, registry: Registry, client, stop_requested: Callable[[], bool] | None = None,
                 *, compact_context: bool = True):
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
        if type(compact_context) is not bool:raise ValueError('compact_context must be boolean')
        self.compact_context = compact_context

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

    def _queue_repair(self, lane, parent, histories, response, error, candidate_id=None):
        """Keep every received proposal; resume its latest revision at a later checkpoint."""
        with self.registry._locked():
            state = self.registry._read()
            queue = state.setdefault('repair_queue', {})
            previous = queue.get(lane, {})
            item = dict(lane=lane, status='repair_pending', parent_version_id=parent['version_id'],
                        response=deepcopy(response), error=str(error),
                        displayed_task_ids=sorted(histories), candidate_id=candidate_id,
                        revision=previous.get('revision', 0) + 1)
            queue[lane] = item
            state['history'].append(dict(event='proposal_repair_queued', **deepcopy(item)))
            self.registry._write(state)

    def _finish_repair(self, lane, result):
        with self.registry._locked():
            state = self.registry._read()
            item = state.get('repair_queue', {}).get(lane)
            if item and item['status'] == 'repair_pending':
                item['status'] = 'model_abstained' if result['status'] == 'no_change' else 'resolved'
                item['result'] = deepcopy(result)
                state['history'].append(dict(event='proposal_repair_resolved', lane=lane, result=deepcopy(result)))
                self.registry._write(state)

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
                       "accepted_source_steps": {key: [step["step"] for step in value["transitions"]]
                                                 for key, value in batch.items()},
                       "reply_schema": {"decision": "propose|no_change|retrieve",
                           "record": {"condition": "nonempty string", "lesson": "nonempty string",
                                      "avoid_when": "string (empty allowed)",
                                      "sources": [{"task_id": "displayed training task ID",
                                                   "steps": ["exact displayed integer step ID"]}]},
                           "no_change": {"decision": "no_change", "reason": "string"},
                           "propose": {"decision": "propose",
                               ("task_experiences" if lane == "task" else "collaboration_experiences"): [
                                   {"condition": "when applicable", "lesson": "specific hypothesis",
                                    "avoid_when": "", "sources": [{"task_id": "displayed ID", "steps": [0]}]}]}},
                       "published_experiences": parent["task_experiences" if lane == "task" else "collaboration_experiences"]}
            if lane == "workflow":
                payload.update(graph=parent["graph"], unvalidated_hypotheses=pending,
                               graph_schema={"keys": ["entry", "max_visits", "nodes"],
                                             "node_keys": ["id", "role", "when", "next"],
                                             "roles": ["converter", "monitor", "planner", "remember", "solver"],
                                             "when": ["always", "has_transition", "needs_plan", "stalled"],
                                             "constraints": "acyclic, all nodes reachable, at most32 visits; one or more Solver nodes; "
                                                            "every terminal must be unconditional Solver; nonterminal Solver only drafts "
                                                            "an action, GUI executes only the final terminal Solver output",
                                             "next": "node ID, null only for terminal Solver, or "
                                                     "{condition: predicate, true: node ID, false: node ID}; branch "
                                                     "reads current state after the role finishes",
                                             "review_example": {"entry": "draft", "max_visits": 8, "nodes": [
                                                 {"id": "draft", "role": "solver", "when": "always", "next": "review"},
                                                 {"id": "review", "role": "monitor", "when": "always", "next": "revision"},
                                                 {"id": "revision", "role": "solver", "when": "always", "next": None}]}})
                if self.config.get('design')=='solver_seed_v1':
                    payload.update(starting_workflow='Solver only; no mandatory helper roles',
                        role_permissions=deepcopy(self.features),
                        inline_capabilities={'semantic_route':self.features['exploration'],
                                             'task_local_experience':self.features['local_memory']},
                        evolution_objective='Add, remove or reorder allowed role nodes and change their predicates '
                            'when raw trajectories show a failure or avoidable coordination cost. Propose the smallest '
                            'testable workflow hypothesis even when its benefit is uncertain; the paired screen will assess it. '
                            'Do not require proof of improvement at proposal time. A missing planner or '
                            'monitor may be diagnosed from Solver failures; their prior invocation is not required. '
                            'Do not add every role by default. Account for inline capabilities and extra model cost.')
            instruction = ("Return JSON only. Learn from the supplied completed training trajectories; "
                           "Use official_score when present as the final graded outcome; a missing score is unknown. "
                           "do not fabricate steps. condition and lesson must be nonempty strings; avoid_when must be a string "
                           "(empty is allowed). Do not use lists or objects for those fields. Records contain condition, lesson, avoid_when, "
                           "sources:[{task_id,steps}]. Return decision=no_change with reason if unsupported. "
                           "Only cite source steps present in displayed full training_trajectories. "
                           "Use history_index to find relevant prior episodes. You may return "
                           "{decision:'retrieve',task_ids:[...]} to inspect their full raw trajectories, "
                           "at most two retrieval round trips before proposing or abstaining. "
                           "Otherwise decision=propose. " +
                           ("Include task_experiences only. Workflow and collaboration edits are forbidden."
                            if lane == "task" else
                            "Include collaboration_experiences and an executable complete graph matching graph_schema. "
                            "When raw failures or inefficient hand-offs support a concrete hypothesis, propose a small testable workflow "
                            "change without assuming its benefit is proven. If no testable hypothesis exists, return no_change with "
                            "a specific evidence-based reason. Task experiences are forbidden. "
                            "Historical hypotheses remain unvalidated and must be checked against raw source steps."))
            try:
                messages = [{"role": "system", "content": instruction},
                            {"role": "user", "content": _json(payload)}]
                displayed = deepcopy(batch)
                queued = state.get('repair_queue', {}).get(lane)
                if queued and queued['status'] == 'repair_pending':
                    prior_raw = {tid: deepcopy(histories[tid]) for tid in queued['displayed_task_ids']}
                    displayed.update(prior_raw)
                    messages.append({'role': 'user', 'content': _json({
                        'request': 'Continue repairing this saved proposal. Revise against the CURRENT parent graph '
                                   'and the raw evidence. Address the exact error or paired-test regression below. '
                                   'Return a complete proposal; keep unrelated current-parent improvements. '
                                   'Abstain only with an explicit evidence-based reason.',
                        'saved_proposal': queued, 'current_parent_graph': parent['graph'],
                        'training_trajectories': prior_raw})})
                    self.registry._event(dict(event='proposal_repair_resumed', lane=lane,
                        old_parent_version_id=queued['parent_version_id'], parent_version_id=parent['version_id']))
                retrievals = []
                format_repairs = 0
                latest_repair_pair = None
                while True:
                    self._check_stop()
                    wire=deepcopy(messages)
                    if self.compact_context:
                        wire,packing=prepare_messages(messages)
                        if packing['changed']:
                            self.registry._event(dict(event='prompt_context_packed',lane=lane,**packing))
                    response = self.client.complete("learn_" + lane, wire)
                    self._check_stop()
                    if not isinstance(response, dict) or response.get("decision") != "retrieve":
                        # Only a response received successfully and rejected locally can
                        # be repaired. Transport exceptions never enter this block.
                        try:
                            lane_result = self._propose(lane, parent, displayed, response,
                                                        exposed_task_ids=list(histories))
                            self._finish_repair(lane, lane_result)
                            break
                        except (ValueError, TypeError, KeyError) as error:
                            self.registry._event({"event": "proposal_format_error", "lane": lane,
                                "parent_version_id": parent["version_id"], "error": str(error),
                                "repair_index": format_repairs, "response": deepcopy(response)})
                            self._queue_repair(lane, parent, displayed, response, str(error))
                            if format_repairs >= ZH_RELEASE_POLICY["max_format_repairs"]:
                                lane_result = {'status': 'repair_pending', 'error': str(error)}
                                break
                            format_repairs += 1
                            # Keep all source/retrieval evidence, but only the latest
                            # rejected response + correction on the wire. Every raw
                            # response/error remains in durable registry history.
                            if latest_repair_pair is not None:
                                del messages[latest_repair_pair:latest_repair_pair+2]
                            latest_repair_pair=len(messages)
                            messages.extend([{"role": "assistant", "content": _json(response)},
                                {"role": "user", "content": _json({
                                    "request": "Repair this proposal using the complete original system instruction and schema. "
                                               "Preserve its evidence-grounded intent. Return complete JSON only. "
                                               "A no_change reply cannot contain an actually modified graph; use propose for changes. "
                                               "Put records under task_experiences for task lane or collaboration_experiences for workflow. "
                                               "avoid_when may be empty. Use only enumerated graph predicates and node IDs. "
                                               "For a review loop use distinct draft and final Solver nodes in an acyclic graph. "
                                               "Never invent source task IDs or steps.",
                                    "validation_error": str(error), "repair_attempt": format_repairs,
                                    "repairs_remaining": ZH_RELEASE_POLICY["max_format_repairs"] - format_repairs,
                                    "reply_schema": payload["reply_schema"],
                                    "graph_schema": payload.get("graph_schema"),
                                    "parent_graph": parent["graph"],
                                    "accepted_source_steps": {key: [item["step"] for item in value["transitions"]]
                                                              for key, value in displayed.items()}})}])
                            continue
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
                lane_result["history_retrievals"] = retrievals
                lane_result["format_repairs"] = format_repairs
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
        original = deepcopy(response)
        response, changes = normalize_proposal(response, lane)
        if changes:
            self.registry._event(dict(event='proposal_normalized', lane=lane,
                parent_version_id=parent['version_id'], changes=changes, original=original, normalized=deepcopy(response)))
        if not isinstance(response, dict) or response.get("decision") not in ("propose", "no_change"):
            raise ValueError("model must explicitly return propose or no_change")
        forbidden = ("graph", "collaboration_experiences") if lane == "task" else ("task_experiences",)
        if any(key in response for key in forbidden):
            raise ValueError("proposal edits a different learning lane")
        response = deepcopy(response)
        if response["decision"] == "no_change" and lane == "workflow":
            graph = response.get("graph")
            if graph is not None:
                if execution_signature(validate_graph(graph)) != execution_signature(parent["graph"]):
                    response['decision'] = 'propose'
                else:
                    response.pop("graph")
            # Grounded lessons with the unchanged graph are retained as hypotheses,
            # even when the model chooses not to change runtime behavior this round.
            if response.get("collaboration_experiences"):
                response["decision"] = "propose"
                response["graph"] = parent["graph"]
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

    def _save_evaluation_progress(self, candidate_id, report):
        """Write before/after each dispatch so a crash cannot silently replay it."""
        with self.registry._locked():
            state = self.registry._read()
            state["candidates"][candidate_id]["evaluation_progress"] = deepcopy(report)
            self.registry._write(state)

    def pending_evaluations(self):
        """Only known zero-start failures can resume at the next checkpoint."""
        return [candidate["candidate_id"] for candidate in self.registry.candidates()
                if candidate.get('status') == 'proposed' or (candidate.get("status") == "inconclusive"
                and (candidate.get("evaluation_progress", {}).get("retry_eligible") is True
                     or candidate.get('evaluation_progress', {}).get('next_pair_eligible') is True))]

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
        declared = state["identity"]["validation_tasks"]
        if getattr(evaluator, 'fragment', False):
            return self._evaluate_fragment(candidate, state, evaluator)
        if not any(task['split'] == 'development' for task in declared):
            return {"status": "blocked_validation", "reason": "predeclare an independent development task"}
        # Selected before any execution; never inspect outcomes to choose easy tasks.
        development = [task for task in declared if task['split'] == 'development']
        saved = deepcopy(candidate.get('evaluation_progress'))
        pair_index = saved.get('pair_index', 0) if saved else 0
        prior_attempts = saved.get('prior_attempts', []) if saved else []
        if saved and saved.get('next_pair_eligible') is True:
            prior_attempts = [*prior_attempts, {k: v for k, v in saved.items() if k != 'prior_attempts'}]
            pair_index += 1
            saved = None
        tasks = [development[pair_index]]
        parent = state["versions"][candidate["parent_version_id"]]
        report = saved
        if report is not None:
            if report.get("manifest_sha256") != _digest(tasks):
                raise ValueError("saved evaluation manifest changed")
            saved_between_calls = not report.get("inflight") and "status" not in report
            if report.get("inflight") or (report.get("retry_eligible") is not True and not saved_between_calls):
                return {"status": "inconclusive" if report.get("inflight") else report.get("status", "inconclusive"),
                        "reason": "saved_attempt_not_safe_to_replay", "candidate_id": candidate_id,
                        "evidence_level": "limited_one_pair", "pairs": deepcopy(report["pairs"])}
            if report.get("retry_eligible"):
                report["retry_count"] += 1
            report["retry_eligible"] = False
            for key in ("error", "error_type", "reason"):
                report.pop(key, None)
        else:
            report = {"mode": mode, "manifest_sha256": _digest(tasks), "selected_tasks": tasks,
                      "policy": deepcopy(ZH_RELEASE_POLICY), "evidence_level": "limited_one_pair",
                      "provisional": True, "heldout_benefit_proven": False,
                      "pairs": [], "retry_count": 0, "retry_eligible": False, "inflight": None,
                      "pair_index": pair_index, "prior_attempts": prior_attempts, "next_pair_eligible": False}
        stopped = False
        try:
            for task in tasks:
                pair = next((item for item in report["pairs"] if item["task_id"] == task["task_id"]), None)
                if pair is None:
                    pair = {"task_id": task["task_id"], "split": task["split"]}
                    report["pairs"].append(pair)
                for side, version in (("baseline", parent), ("candidate", candidate["version"])):
                    if side in pair:
                        # Recheck bindings of reusable, already completed evidence.
                        self._checked_outcome(pair[side], task, version)
                        continue
                    self._check_stop()
                    report["inflight"] = {"task_id": task["task_id"], "side": side,
                                          "version_id": version["version_id"]}
                    self._save_evaluation_progress(candidate_id, report)
                    outcome = evaluator(deepcopy(task), deepcopy(version))
                    report["inflight"] = None
                    if (isinstance(outcome, dict) and outcome.get("engineering_error") is True
                            and outcome.get("task_id") == task["task_id"]
                            and outcome.get("version_id") == version["version_id"]):
                        report.setdefault("engineering_attempts", []).append(deepcopy(outcome))
                        safe = (outcome.get("retry_safe_zero_start") is True
                                and all(type(outcome.get(key)) is int and outcome[key] == 0
                                        for key in ("actual_requests", "actions"))
                                and outcome.get("environment_clean") is True)
                        report["retry_eligible"] = safe and report["retry_count"] < ZH_RELEASE_POLICY["max_zero_start_retries"]
                        # A returned, fully bound engineering result ends this attempt.
                        # At the next checkpoint use the next predeclared independent pair;
                        # never resend the failed request or select a task by its score.
                        report['next_pair_eligible'] = (not report['retry_eligible']
                            and pair_index + 1 < len(development)
                            and outcome.get('completed') is False
                            and type(outcome.get('actual_requests')) is int
                            and type(outcome.get('actions')) is int
                            and type(outcome.get('cost')) in (int, float)
                            and math.isfinite(outcome['cost']) and outcome['cost'] >= 0)
                        raise RuntimeError("engineering validation incomplete; model quality unmeasured")
                    pair[side] = self._checked_outcome(outcome, task, version)
                    self._save_evaluation_progress(candidate_id, report)
                    self._check_stop()
            pairs = report["pairs"]
            splits = {}
            for split in ("development",):
                members = [pair for pair in pairs if pair["split"] == split]
                splits[split] = {"count": len(members),
                                 "baseline_mean": sum(pair["baseline"]["score"] for pair in members) / len(members),
                                 "candidate_mean": sum(pair["candidate"]["score"] for pair in members) / len(members)}
            score_delta = sum(pair["candidate"]["score"] - pair["baseline"]["score"] for pair in pairs)
            cost_delta = sum(pair["candidate"]["cost"] - pair["baseline"]["cost"] for pair in pairs)
            passed = score_delta >= -1e-12
            report.update(split_quality=splits, score_delta=score_delta, cost_delta=cost_delta,
                          status="passed" if passed else "revision_pending", retry_eligible=False,
                          reason="one_pair_noninferior" if passed else "quality_regression_revise")
        except LearningStopped:
            stopped = True
            report.update(status="stopped", reason="caller_stop", retry_eligible=False)
        except Exception as exc:
            report.update(status="inconclusive", error_type=type(exc).__name__, error=str(exc),
                          reason="engineering_or_incomplete_evidence")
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
                stored["publication_evidence"] = {"provisional": True, "level": "limited_one_pair",
                                                  "heldout_benefit_proven": False, "policy": deepcopy(ZH_RELEASE_POLICY)}
                report["status"] = "published"
                report["version_id"] = version["version_id"]
            elif report["status"] in ("inconclusive", "revision_pending", "stopped"):
                stored["status"] = report["status"]
            stored["evaluation_progress"] = deepcopy(report)
            stored["evaluations"].append(deepcopy(report))
            latest["history"].append({"event": "candidate_evaluated", "candidate_id": candidate_id,
                                      "status": report["status"], "mode": mode,
                                      "evidence_level": "limited_one_pair", "provisional": True})
            self.registry._write(latest)
        if report['status'] == 'revision_pending':
            key = 'task_experiences' if candidate['lane'] == 'task' else 'collaboration_experiences'
            reply = dict(decision='propose', **{key: candidate['new_experiences']})
            if candidate['lane'] == 'workflow':
                reply['graph'] = candidate['version']['graph']
            self._queue_repair(candidate['lane'], parent,
                {tid: state['training_trajectories'][tid] for tid in candidate['displayed_task_ids']},
                reply, _json({'reason': report['reason'], 'pairs': report['pairs']}), candidate_id)
        if stopped:
            raise LearningStopped("evaluation stopped; partial execution evidence retained")
        return deepcopy(report)

    def _evaluate_fragment(self, candidate, state, evaluator):
        """Low-barrier local trial, explicitly not an official task-quality test."""
        parent = state['versions'][candidate['parent_version_id']]
        tasks = evaluator.select(candidate, parent)
        if not tasks:
            return {'status': 'inconclusive', 'reason': 'no_available_real_fragment',
                    'candidate_id': candidate['candidate_id']}
        report = deepcopy(candidate.get('fragment_progress'))
        if report and report.get('inflight'):
            return dict(report, status='inconclusive', reason='unknown_dispatch_not_replayed')
        if report and report.get('status') in ('published', 'revision_pending', 'inconclusive'):
            return report
        report = report or dict(status='evaluating', evidence_level='local_executable_trial',
            provisional=True, quality_gain_proven=False, official_score=None,
            pairs=[], inflight=None, selected_tasks=tasks)
        def save():
            with self.registry._locked():
                latest=self.registry._read()
                latest['candidates'][candidate['candidate_id']]['fragment_progress']=deepcopy(report)
                self.registry._write(latest)
        try:
            for task in tasks:
                pair = next((p for p in report['pairs'] if p['task_id']==task['task_id']), None)
                if pair is None:
                    pair=dict(task_id=task['task_id']);report['pairs'].append(pair)
                for side, version in [('baseline',parent),('candidate',candidate['version'])]:
                    if side in pair:continue
                    self._check_stop()
                    report['inflight']=dict(side=side,version_id=version['version_id']);save()
                    outcome=evaluator(deepcopy(task),deepcopy(version))
                    report['inflight']=None
                    pair[side]=self._checked_outcome(outcome,task,version);save()
                if pair['baseline']['input_sha256'] != pair['candidate']['input_sha256']:
                    raise ValueError('fragment intervention input mismatch')
            passed=all(p['candidate']['score']==1 for p in report['pairs'])
            report.update(status='published' if passed else 'revision_pending',
                          reason='local_protocol_valid_trial' if passed else 'local_protocol_failure_revise')
        except LearningStopped:raise
        except Exception as error:
            report.update(status='inconclusive',error=str(error))
        with self.registry._locked():
            latest=self.registry._read();stored=latest['candidates'][candidate['candidate_id']]
            if latest['active_version_id'] != candidate['parent_version_id']:
                report['status']='stale_parent'
            elif report['status']=='published':
                version=candidate['version'];latest['versions'][version['version_id']]=version
                latest['active_version_id']=version['version_id']
                stored['publication_evidence']=dict(provisional=True,level='local_executable_trial',
                    quality_gain_proven=False,heldout_benefit_proven=False,policy=deepcopy(ZH_RELEASE_POLICY))
            stored['status']=report['status'];stored['fragment_progress']=deepcopy(report)
            stored['evaluations'].append(deepcopy(report))
            latest['history'].append(dict(event='fragment_evaluated',candidate_id=candidate['candidate_id'],status=report['status']))
            self.registry._write(latest)
        if report['status']=='revision_pending':
            key='task_experiences' if candidate['lane']=='task' else 'collaboration_experiences'
            response=dict(decision='propose',**{key:candidate['new_experiences']})
            if candidate['lane']=='workflow':response['graph']=candidate['version']['graph']
            self._queue_repair(candidate['lane'],parent,
                {tid:state['training_trajectories'][tid] for tid in candidate['displayed_task_ids']},
                response,_json(report),candidate['candidate_id'])
        return report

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
