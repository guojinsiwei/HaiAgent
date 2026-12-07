"""Five independent role handlers coordinated by a fixed per-episode graph."""
from collections import deque
from dataclasses import asdict
from functools import partial
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from time import monotonic

from PIL import Image, ImageChops, ImageStat
from .actions import parse_sequence, single_action_retry
from .records import Trace, Result
from .session import Session, Halt
from .core import Graph, Settings, monitor_object, object_reply
from .interfaces import Environment, Model
from .context import with_memory
from .memory import TaskMemory
from .verification import evidence_problem, scoped_criteria, uniform_image
from .roles import (checkpoint_payload, normalize_reply, validate_converter, validate_monitor,
                    validate_criteria, validate_review, validate_memory_monitor, valid_probe)


def view(png):
    with Image.open(BytesIO(png)) as im:
        return im.convert("RGB").resize((320, 180))


def similar(a, b):
    return max(ImageStat.Stat(ImageChops.difference(a, b)).mean) <= 0.5


class Episode:
    def __init__(self, goal, env, model, graph, settings, trace, repair=None):
        self.goal, self.env, self.model = goal, env, model
        self.graph, self.settings, self.trace = graph, settings, trace
        self.result = Result()
        self.session = Session(model, settings, self.result, self.log)
        self.recent = deque(maxlen=8)
        self.history = deque(maxlen=12)
        self.archive = deque(maxlen=6)
        self.memory = TaskMemory() if settings.memory_mode == "semantic" else None
        self.contract = None
        self.plan = ""
        self.feedback = ""
        self.monitor_result = {}
        self.monitor_cache = None
        self.frame = None
        self.frame_id = ""
        self.stalled = 0
        self.visits = deque(maxlen=8)
        self.reviewed_action = None
        self.routes = []
        self.pending = deque()
        self.checkpoints = {}
        self.failed_routes = deque(maxlen=12)
        self.route_recoveries = 0
        self.criteria = {}
        self.blocked_at = None
        self.recovery = None
        if repair:
            from .maintenance import ProtocolRecovery
            self.recovery = ProtocolRecovery(repair, trace.directory / "repairs.jsonl",
                                             precheck_action_intent=settings.memory_mode == "semantic")

    def log(self, event, **values):
        if self.trace:
            self.trace.event(event, **values)

    def observe(self):
        if monotonic() >= self.session.deadline:
            raise Halt("time_limit", "episode deadline reached")
        self.frame = self.env.observe()
        # Decode here so malformed observations fail before any model call.
        view(self.frame)
        self.frame_id = sha256(self.frame).hexdigest()
        self.log("observation", frame=self.frame_id)
        if self.trace and self.trace.save_frames:
            path = self.trace.directory / (self.frame_id + ".png")
            if not path.exists():
                path.write_bytes(self.frame)

    def request(self, role, state, images=None):
        evidence = images if images is not None else [("Current screen", self.frame)]
        return self.session.request(role, state, evidence)

    def role_state(self, role, state):
        if self.memory is None:
            return state
        packet = with_memory(role, state, self.memory, step=self.result.actions, frame_id=self.frame_id)
        remaining = self.settings.max_actions - self.result.actions
        if role in {"planner", "solver"}:
            packet["remaining_gui_actions"] = remaining
        elif role == "monitor" and 0 < remaining <= self.settings.max_actions // 5:
            packet["remaining_gui_actions"] = remaining
            packet["delivery_check"] = ("Identify unfinished requested outputs and any required save or submission. "
                                        "Set replan if the existing route cannot deliver them within the remaining actions.")
        return packet

    def remember_failure(self, reason, route):
        if self.memory is not None:
            self.memory.record_failure(self.result.actions, self.frame_id, reason, route, self.frame)
            self.log("memory_route_rejected", step=self.result.actions, frame=self.frame_id,
                     reason=reason, route=route)

    def structured(self, role, state, validate, images=None):
        for attempt in range(2):
            try:
                raw = self.request(role, state, images)
                if role == "monitor" and self.memory is not None:
                    value = monitor_object(raw)
                else:
                    value = object_reply(raw)
                normalized = normalize_reply(role, value, state)
                if normalized != value:
                    self.log("role_reply_normalized", role=role, source_request=self.result.calls,
                             original=value, normalized=normalized)
                value = normalized
                validate(value)
                return value
            except (ValueError, TypeError, KeyError) as exc:
                source_request = self.result.calls
                self.log("invalid_role_reply", role=role, reason=str(exc), text=raw, source_request=source_request)
                if self.recovery:
                    value = self.recovery.repair_role(raw, str(exc), role, state, validate, self.frame_id,
                        source_request, lambda payload: self.request_repair(payload, images=[]))
                    if value is not None:
                        self.result.repaired_role_replies += 1
                        self.log("repair_role_accepted", role=role, source_request=source_request)
                        return value
                state = {**state, "format_feedback": str(exc)+". Return the required JSON schema with complete values."}
        raise Halt("protocol_error", role + " returned two invalid replies")

    def convert(self):
        self.contract = self.structured("converter", {"original_task": self.goal},
                                       partial(validate_converter, original_task=self.goal))
        self.log("contract", value=self.contract)

    def planning_state(self):
        return {"original_task": self.goal, "contract": self.contract, "plan": self.plan, "recent": list(self.recent),
                "monitor": self.monitor_result, "feedback": self.feedback,
                "checkpoints": checkpoint_payload(self.checkpoints.values()), "failed_routes": list(self.failed_routes)}

    def plan_route(self):
        if self.pending:
            self.log('sequence_cancelled',remaining=[asdict(a) for a in self.pending],reason='replanning')
            self.pending.clear()
        route = self.request("planner", self.role_state("planner", self.planning_state())).strip()
        if not route:
            raise Halt("protocol_error", "Planner returned an empty route")
        self.plan = route
        self.log("plan", value=route)

    def monitor(self):
        state = {"original_task": self.goal, "contract": self.contract, "plan": self.plan,
                 "latest": self.recent[-1], "checkpoints": checkpoint_payload(self.checkpoints.values())}
        state = self.role_state("monitor", state)
        key = sha256(self.frame + json.dumps(state, sort_keys=True).encode()).hexdigest()
        if self.monitor_cache and self.monitor_cache[0] == key:
            self.monitor_result = self.monitor_cache[1]
            self.log("cache_hit", role="monitor", frame=self.frame_id)
            return
        self.monitor_result = self.structured("monitor", state, validate_memory_monitor if self.memory is not None
                                              else validate_monitor)
        if self.memory is not None:
            if "probe" in self.monitor_result:
                probe = self.monitor_result["probe"]
                bound = self.memory.bind_probe(probe, state) if valid_probe(probe) else None
                if bound is None:
                    self.log("memory_note_discarded", step=self.result.actions, frame=self.frame_id,
                             reason="invalid optional probe or unavailable route reference")
                    self.monitor_result = {k: v for k, v in self.monitor_result.items() if k != "probe"}
                else:
                    self.monitor_result = {**self.monitor_result, "probe": bound}
            self.memory.record_monitor(self.result.actions, self.frame_id, self.monitor_result, self.frame)
            self.log("memory_observation", step=self.result.actions, frame=self.frame_id,
                     observation=self.monitor_result)
        for point in self.monitor_result.get('checkpoints',[]):
            if point['item'] not in self.checkpoints and len(self.checkpoints)>=128:
                self.log('checkpoint_capacity',omitted=point)
                continue
            self.checkpoints[point['item']]={**point,'frame':self.frame_id,'action':self.result.actions}
        if self.monitor_result.get('checkpoints'):
            self.log('checkpoints',items=list(self.checkpoints.values()))
        self.monitor_cache = (key, self.monitor_result)

    def schedule(self, trigger):
        path = getattr(self.graph, trigger)
        self.routes.append((trigger, tuple(path)))
        self.log("graph_path", trigger=trigger, path=list(path))
        for role in path[:-1]:
            {"converter": self.convert, "planner": self.plan_route, "monitor": self.monitor}[role]()
        planner_after_monitor = "planner" in path and ("monitor" not in path or path.index("planner") > path.index("monitor"))
        if self.monitor_result.get("replan") and not planner_after_monitor:
            self.log("recovery_edge", source="monitor", target="planner")
            self.routes.append(("monitor_request", ("monitor", "planner", "solver")))
            self.plan_route()

    def repeated(self, action, *, queued=False):
        if action.kind in {"wait", "done", "blocked"}:
            return False
        if queued:
            # A planned series can legitimately visit nearby targets or repeat a key on different screens.
            return sum(old == action and frame == self.frame_id for old, _, frame in self.history) >= 3
        count = 0
        for old, old_view, old_frame in self.history:
            if old.kind != action.kind or old.args.keys() != action.args.keys():
                continue
            matches = all(abs(v - action.args[k]) <= 8 if k in {"x", "y", "to_x", "to_y"}
                          else v == action.args[k] for k, v in old.args.items())
            unchanged = self.frame_id==old_frame if action.kind in {'press','hotkey','type'} else similar(view(self.frame),old_view)
            count += bool(matches and unchanged)
        return count >= 3

    def request_repair(self, state, images=None):
        before = (self.result.calls, self.result.input_tokens, self.result.output_tokens, self.result.unknown_usage)
        try:
            return self.request("repair", state, images)
        finally:
            self.recovery.record(event="usage", case=self.recovery.cases,
                submitted=self.result.calls > before[0], request=self.result.calls,
                input_tokens=self.result.input_tokens - before[1],
                output_tokens=self.result.output_tokens - before[2],
                unknown_usage=self.result.unknown_usage - before[3])

    def solve(self):
        format_retry = False
        retry_feedback = ""
        for attempt in range(2):
            repaired = False
            from_queue=bool(self.pending)
            try:
                if self.pending:
                    action=self.pending.popleft()
                else:
                    state = self.role_state("solver", self.planning_state())
                    if retry_feedback:
                        # Only this proposal needs a correction. Route feedback
                        # stays available for memory retrieval and later steps.
                        state["feedback"] = retry_feedback
                    if format_retry:
                        state["_single_action_retry"] = True
                    raw = self.request("solver", state)
                    if format_retry:
                        sequence = [single_action_retry(raw, self.frame)]
                    else:
                        sequence = parse_sequence(raw, self.frame, extended=self.memory is not None)
                    if self.memory is not None and len(sequence) > state["remaining_gui_actions"]:
                        remaining = state["remaining_gui_actions"]
                        self.log("sequence_over_budget", proposed=len(sequence), remaining=remaining,
                                 source_request=self.result.calls, frame=self.frame_id)
                        retry_feedback = (f"Your proposed sequence requires {len(sequence)} GUI actions. "
                                         f"The whole sequence was withheld; {remaining} actions remain. "
                                         "Use the current screen to choose a route that fits, prioritizing the actual "
                                         "deliverable. Claim completion only for an already observed result.")
                        if attempt == 1:
                            raise Halt("unverified", "Solver did not supply a sequence within the remaining GUI budget")
                        continue
                    action=sequence[0]
                    self.pending.extend(sequence[1:])
                    if len(sequence)>1:
                        self.log('action_sequence',actions=[asdict(a) for a in sequence])
            except ValueError as exc:
                self.log("invalid_action", reason=str(exc), source_request=self.result.calls, text=raw)
                if self.memory is None:
                    self.feedback = (str(exc) + ". Return a complete python code block with the next literal GUI action. "
                                     "Include explicit coordinates or keys. Narration alone cannot be executed.")
                action = None
                if self.recovery and not format_retry:
                    action = self.recovery.repair(raw, str(exc), self.frame_id, self.frame, self.result.calls,
                                                  self.request_repair)
                if action is None:
                    if self.memory is not None:
                        format_retry = True
                        retry_feedback = str(exc) + ". Give one unambiguous next action for the current screen."
                    continue
                repaired = True
            try:
                if (self.memory is not None or not from_queue) and self.repeated(action, queued=from_queue):
                    self.feedback = "Repeated control blocked on a recurring screen. Select a different route."
                    self.log("repeat_blocked", action=asdict(action), frame=self.frame_id)
                    self.remember_failure(self.feedback, json.dumps(asdict(action), ensure_ascii=False, sort_keys=True))
                    self.failed_routes.append(dict(action=asdict(action),frame=self.frame_id,reason=self.feedback))
                    if from_queue:
                        self.log("sequence_cancelled", reason="repeated_on_unchanged_frame",
                                 remaining=[asdict(a) for a in (action, *self.pending)])
                        self.pending.clear()
                    if self.route_recoveries>=2:
                        raise Halt('stalled','two recovery routes failed to avoid repeated controls')
                    self.route_recoveries+=1
                    self.observe()
                    if from_queue:
                        self.monitor()
                    self.plan_route()
                    return self.solve()
                if repaired:
                    self.result.repaired_actions += 1
                    self.log("repair_accepted", action=asdict(action), frame=self.frame_id)
                return action
            except ValueError as exc:
                if self.memory is None:
                    self.feedback = str(exc)
                else:
                    retry_feedback = str(exc)
                self.log("invalid_action", reason=str(exc))
        raise Halt("protocol_error", "two invalid action proposals")

    def review_with_evidence(self, state, archive):
        """Deliver up to two earlier images. A verdict citing unseen pixels is a request, never a decision."""
        inspected = []
        while True:
            images = [("Requested earlier screen " + name, archive[name]) for name in inspected]
            images.append(("Current screen", self.frame))
            shown = {self.frame_id, *inspected}
            remaining = 2 - len(inspected)
            packet = {**state, "observed_frame_ids": sorted(shown), "remaining_inspections": remaining}
            # Reject invented IDs and malformed judgments before fetching anything. This
            # outer check admits a provisional *request* for real, available pixels.
            check = partial(validate_review, criterion_count=len(state["criteria"]),
                            available_frames=archive, current_frame=self.frame_id)
            proposal = self.structured("critic", packet, partial(check, shown_frames=shown.union(archive)), images)
            if "inspect" in proposal:
                target = proposal["inspect"]
                cause = "inspect"
            else:
                target = next((frame for item in proposal["checks"] for frame in item["frames"]
                               if frame not in shown), None)
                if target is None:
                    check(proposal, shown_frames=shown)
                    if state.get("mode") == "completion":
                        pixels = {**archive, self.frame_id: self.frame}
                        uniform = {}
                        def is_uniform(frame):
                            if frame not in uniform:
                                uniform[frame] = uniform_image(pixels[frame])
                            return uniform[frame]
                        issue = evidence_problem(state["criteria"], proposal, is_uniform, original_task=self.goal)
                        if issue:
                            self.feedback = issue + " Check the requested output again through the GUI."
                            self.log("critic_evidence_conflict", reason=issue, shown=sorted(shown))
                            return None
                    return proposal
                cause = "unseen_citation"
            if target in shown or remaining == 0:
                self.feedback = ("Archived images did not settle the terminal claim. Perform a new GUI check "
                                 "on the requested output or setting before resubmitting.")
                self.log("critic_evidence_unresolved", requested=target, shown=sorted(shown), reason=cause)
                return None
            self.log("critic_evidence_requested", requested=target, reason=cause)
            inspected.append(target)

    def critique(self, answer, *, failure=False):
        mode='infeasibility' if failure else 'completion'
        review_key=(self.result.actions,mode)
        if self.reviewed_action == review_key:
            raise Halt("blocked" if failure else "unverified", "terminal claim resubmitted without a GUI check")
        self.reviewed_action = review_key
        self.observe()
        path = self.graph.finish
        self.routes.append(("finish", path))
        self.log("graph_path", trigger="finish", path=list(path))
        archive = dict(self.archive)
        if self.memory is not None:
            archive.update(self.memory.archive())
        if mode not in self.criteria:
            validate = (partial(scoped_criteria, original_task=self.goal)
                        if self.memory is not None and not failure else validate_criteria)
            criteria=self.structured('critic',dict(phase='criteria',mode=mode,original_task=self.goal),validate,[])
            self.criteria[mode]=criteria['criteria']
            self.log('verification_criteria',mode=mode,criteria=self.criteria[mode])
        state = {"phase":"review", "mode":mode, "original_task": self.goal,
                 "criteria":self.criteria[mode], "untrusted_claim": answer,
                 "recent": list(self.recent),
                 "available_frames": list(archive), "current_frame_id":self.frame_id,
                 "observed_frame_ids":[self.frame_id]}
        state = self.role_state("critic", state)
        shown_frames={self.frame_id}
        check = partial(validate_review, criterion_count=len(self.criteria[mode]), available_frames=archive,
                        shown_frames=shown_frames, current_frame=self.frame_id)
        if self.memory is not None:
            verdict = self.review_with_evidence(state, archive)
            if verdict is None:
                self.log("completion_rejected", evidence=self.feedback)
                self.remember_failure(self.feedback, mode + ": " + answer)
                return
        else:
            verdict = self.structured("critic", state, check)
            if "inspect" in verdict:
                name = verdict["inspect"]
                shown_frames.add(name)
                state['observed_frame_ids']=sorted(shown_frames)
                state["instruction"] = "Give a final accept/evidence verdict using both frames."
                verdict = self.structured("critic", state, check,
                    [("Requested earlier screen " + name, archive[name]), ("Current screen", self.frame)])
            if "inspect" in verdict:
                raise Halt("unverified", "Critic did not give a final verdict")
        self.feedback = verdict["evidence"]
        if verdict["accept"]:
            self.result.answer = answer
            raise Halt("infeasible" if failure else "verified", verdict["evidence"])
        self.log("completion_rejected", evidence=self.feedback)
        self.remember_failure(self.feedback, mode + ": " + answer)

    def execute(self):
        self.observe()
        self.schedule("begin")
        while self.result.actions < self.settings.max_actions:
            action = self.solve()
            if action.kind == "done":
                self.critique(action.args["answer"])
                continue
            if action.kind == "blocked":
                if self.blocked_at==self.result.actions:
                    raise Halt('blocked','infeasibility claim repeated without new GUI evidence')
                self.blocked_at=self.result.actions
                self.critique(action.args['reason'],failure=True)
                self.failed_routes.append(dict(claim=action.args['reason'],frame=self.frame_id,reason=self.feedback))
                self.plan_route()
                continue
            old = view(self.frame)
            self.history.append((action, old,self.frame_id))
            self.archive.append((self.frame_id, self.frame))
            self.log("dispatch", action=asdict(action), frame=self.frame_id)
            if monotonic() >= self.session.deadline:
                raise Halt("time_limit", "episode deadline reached before dispatch")
            self.env.execute(action)
            self.result.actions += 1
            self.observe()
            if self.memory is not None:
                self.memory.record_effect(self.result.actions, self.frame_id, asdict(action), self.frame)
            current = view(self.frame)
            stagnant = similar(old, current) or any(similar(v, current) for v in self.visits)
            self.stalled = self.stalled + 1 if stagnant else 0
            self.visits.append(current)
            if not stagnant:
                self.route_recoveries=0
            self.recent.append({"action": asdict(action), "frame": self.frame_id,
                                "visual_change": not similar(old, current)})
            self.log("effect", action=asdict(action), frame=self.frame_id, stalled=self.stalled)
            if self.result.actions < self.settings.max_actions and not self.pending:
                self.schedule("recover" if self.stalled >= 2 else "advance")
        if self.pending:
            self.log('sequence_cancelled',reason='action_limit',remaining=[asdict(a) for a in self.pending])
        raise Halt("action_limit", "GUI action budget exhausted")


def run(goal: str, env: Environment, model: Model, *, graph=None, settings=None, trace=None, task_id=None,
        split="test", case_version=None, repair=None) -> Result:
    if not isinstance(goal, str) or not goal.strip() or split not in {"train", "validation", "test"}:
        raise ValueError("invalid task or split")
    if split != "test" and (not case_version or not task_id):
        raise ValueError("learning runs require a task ID and environment/model revision")
    graph, settings = graph or Graph(), settings or Settings()
    if repair is not None and trace is None:
        raise ValueError("action repair requires a trace directory for the experimental records")
    if getattr(model, "settings", settings) != settings:
        raise ValueError("controller and model settings differ")
    episode = Episode(goal, env, model, graph, settings, trace, repair)
    source = sha256()
    for name in ("runtime.py", "session.py", "records.py", "core.py", "roles.py", "interfaces.py",
                 "actions.py", "client.py", "osworld.py", "surf.py", "maintenance.py", "context.py", "memory.py",
                 "verification.py"):
        path = Path(__file__).parent / name
        source.update(name.encode() + b"\0" + path.read_bytes())
    repair_config = asdict(repair) if repair else None
    key = sha256(json.dumps([goal, case_version, asdict(settings), repair_config, source.hexdigest()], sort_keys=True).encode()).hexdigest()
    identity = dict(method="SAGE v11", run_id=trace.run_id if trace else None, task_id=task_id,
                    split=split, graph=graph.to_dict(), graph_id=graph.identity,
                    comparison_key=key if case_version else None, settings=asdict(settings), repair=repair_config,
                    accounting_schema=2, call_budget_scope="five_project_roles")
    episode.log("start", **identity)
    try:
        episode.execute()
    except Halt as stop:
        episode.result.status, episode.result.detail = stop.status, stop.detail
    except Exception as exc:
        episode.result.status = "execution_error"
        episode.result.detail = f"{type(exc).__name__}: {str(exc)[:200]}"
    result = episode.result
    episode.log("end", **asdict(result), tokens=result.tokens, **result.accounting())
    if trace:
        trace.finish({**identity, **asdict(result), "tokens": result.tokens, **result.accounting(),
                      "paths": episode.routes, "score": None})
    return result
