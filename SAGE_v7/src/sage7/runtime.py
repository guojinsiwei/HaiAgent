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
from .actions import parse_sequence, validate as validate_action
from .records import Trace, Result
from .session import Session, Halt
from .core import Graph, Settings, object_reply, unique_object
from .interfaces import Environment, Model
from .roles import (checkpoint_payload, normalize_reply, validate_converter, validate_monitor,
                    validate_criteria, validate_review)

UNCHANGED_WAIT_LIMIT = 3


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
        self.contract = None
        self.plan = ""
        self.feedback = ""
        self.monitor_result = {}
        self.monitor_cache = None
        self.monitor_action = None
        self.frame = None
        self.frame_id = ""
        self.stalled = 0
        self.unchanged_waits = 0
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
            self.recovery = ProtocolRecovery(repair, trace.directory / "repairs.jsonl")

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

    def structured(self, role, state, validate, images=None):
        for attempt in range(2):
            try:
                raw = self.request(role, state, images)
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
                feedback = str(exc) + ". Return the required JSON schema with complete values."
                if role == "critic" and state.get("phase") == "review":
                    feedback += " Copy frame IDs exactly from observed_frame_ids for images you used."
                state = {**state, "format_feedback": feedback}
        raise Halt("protocol_error", role + " returned two invalid replies")

    def convert(self):
        self.contract = self.structured("converter", {"original_task": self.goal},
                                       partial(validate_converter, original_task=self.goal))
        self.log("contract", value=self.contract)

    def planning_state(self):
        budget = {"gui_actions_left": self.settings.max_actions - self.result.actions,
                  "project_calls_left_including_this_request": self.settings.max_calls - self.result.project_calls}
        return {"original_task": self.goal, "contract": self.contract, "plan": self.plan, "recent": list(self.recent),
                "monitor": self.monitor_result, "feedback": self.feedback, "remaining_budget": budget,
                "checkpoints": checkpoint_payload(self.checkpoints.values()), "failed_routes": list(self.failed_routes)}

    def plan_route(self):
        if self.pending:
            self.log('sequence_cancelled',remaining=[asdict(a) for a in self.pending],reason='replanning')
            self.pending.clear()
        route = self.request("planner", self.planning_state()).strip()
        if not route:
            raise Halt("protocol_error", "Planner returned an empty route")
        self.plan = route
        self.log("plan", value=route)

    def monitor(self):
        state = {"original_task": self.goal, "contract": self.contract, "plan": self.plan,
                 "latest": self.recent[-1], "checkpoints": checkpoint_payload(self.checkpoints.values())}
        key = sha256(self.frame + json.dumps(state, sort_keys=True).encode()).hexdigest()
        self.monitor_action = self.result.actions
        if self.monitor_cache and self.monitor_cache[0] == key:
            self.monitor_result = self.monitor_cache[1]
            self.log("cache_hit", role="monitor", frame=self.frame_id)
            return
        self.monitor_result = self.structured("monitor", state, validate_monitor)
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

    def repeated(self, action):
        if action.kind in {"wait", "done", "blocked"}:
            return False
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
        wait_blocked = False
        invalid_proposals = 0
        format_retry = False
        while invalid_proposals < 2:
            repaired = False
            from_queue=bool(self.pending)
            try:
                if self.pending:
                    action=self.pending.popleft()
                else:
                    state = self.planning_state()
                    if format_retry:
                        state["_action_format_retry"] = True
                    raw = self.request("solver", state)
                    if format_retry:
                        proposal = json.loads(raw, object_pairs_hook=unique_object)
                        sequence = [validate_action(proposal, self.frame)]
                    else:
                        sequence = parse_sequence(raw, self.frame)
                    format_retry = False
                    action=sequence[0]
                    self.pending.extend(sequence[1:])
                    if len(sequence)>1:
                        self.log('action_sequence',actions=[asdict(a) for a in sequence])
            except ValueError as exc:
                self.log("invalid_action", reason=str(exc), source_request=self.result.calls, text=raw)
                self.feedback = (str(exc) + ". Return a complete python code block with the next literal GUI action. "
                                 "Include explicit coordinates or keys. Narration alone cannot be executed.")
                action = None
                if self.recovery and not format_retry:
                    action = self.recovery.repair(raw, str(exc), self.frame_id, self.frame, self.result.calls,
                                                  self.request_repair)
                if action is None:
                    invalid_proposals += 1
                    format_retry = True
                    self.feedback = str(exc) + ". Return the next literal GUI action using the required JSON schema."
                    continue
                repaired = True
                format_retry = False
            try:
                if action.kind == "wait" and self.wait_needs_decision():
                    # A buffered tail depends on the refused wait and cannot be executed.
                    if self.pending:
                        self.log("sequence_cancelled", reason="wait_without_progress",
                                 remaining=[asdict(a) for a in self.pending])
                        self.pending.clear()
                    self.feedback = (
                        "Consecutive waits left the screen unchanged and Monitor reports no pending checkpoint. "
                        "Check the original task. If complete, submit computer.terminate(status=\"success\", "
                        "answer=...). If infeasible, submit status=\"failure\" with the obstacle. Otherwise "
                        "choose a concrete GUI action to inspect or continue the task. Critic verifies either claim."
                    )
                    self.log("wait_without_progress", frame=self.frame_id, count=self.unchanged_waits)
                    if wait_blocked:
                        raise Halt("stalled", "repeated wait after an explicit request for a terminal claim or a GUI check")
                    wait_blocked = True
                    continue
                if not from_queue and self.repeated(action):
                    self.feedback = "Repeated control blocked on a recurring screen. Select a different route."
                    self.log("repeat_blocked", action=asdict(action), frame=self.frame_id)
                    self.failed_routes.append(dict(action=asdict(action),frame=self.frame_id,reason=self.feedback))
                    if self.route_recoveries>=2:
                        raise Halt('stalled','two recovery routes failed to avoid repeated controls')
                    self.route_recoveries+=1
                    self.observe()
                    self.plan_route()
                    return self.solve()
                if repaired:
                    self.result.repaired_actions += 1
                    self.log("repair_accepted", action=asdict(action), frame=self.frame_id)
                return action
            except ValueError as exc:
                self.feedback = str(exc)
                self.log("invalid_action", reason=str(exc))
                invalid_proposals += 1
        raise Halt("protocol_error", "two invalid action proposals")

    def wait_needs_decision(self):
        return (self.unchanged_waits >= UNCHANGED_WAIT_LIMIT
                and self.monitor_action == self.result.actions
                and bool(self.monitor_result.get("checkpoints"))
                and all(point["status"] != "pending" for point in self.monitor_result["checkpoints"])
                and all(point["status"] in {"done", "blocked"} for point in self.checkpoints.values()))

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
        if mode not in self.criteria:
            criteria=self.structured('critic',dict(phase='criteria',mode=mode,original_task=self.goal),validate_criteria,[])
            self.criteria[mode]=criteria['criteria']
            self.log('verification_criteria',mode=mode,criteria=self.criteria[mode])
        state = {"phase":"review", "mode":mode, "original_task": self.goal,
                 "criteria":self.criteria[mode], "untrusted_claim": answer,
                 "recent": list(self.recent),
                 "available_frames": list(archive), "current_frame_id":self.frame_id,
                 "observed_frame_ids":[self.frame_id]}
        shown_frames={self.frame_id}
        check = partial(validate_review, criterion_count=len(self.criteria[mode]), available_frames=archive,
                        shown_frames=shown_frames, current_frame=self.frame_id)
        current_image = ("Current screen " + self.frame_id, self.frame)
        verdict = self.structured("critic", state, check, [current_image])
        if "inspect" in verdict:
            name = verdict["inspect"]
            shown_frames.add(name)
            state['observed_frame_ids']=sorted(shown_frames)
            state["instruction"] = "Give a final accept/evidence verdict using both frames."
            verdict = self.structured("critic", state, check,
                [("Requested earlier screen " + name, archive[name]), current_image])
        if "inspect" in verdict:
            raise Halt("unverified", "Critic did not give a final verdict")
        self.feedback = verdict["evidence"]
        if verdict["accept"]:
            self.result.answer = answer
            raise Halt("infeasible" if failure else "verified", verdict["evidence"])
        self.log("completion_rejected", evidence=self.feedback)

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
            current = view(self.frame)
            changed = not similar(old, current)
            self.unchanged_waits = self.unchanged_waits + 1 if action.kind == "wait" and not changed else 0
            stagnant = not changed or any(similar(v, current) for v in self.visits)
            self.stalled = self.stalled + 1 if stagnant else 0
            self.visits.append(current)
            if not stagnant:
                self.route_recoveries=0
            self.recent.append({"action": asdict(action), "frame": self.frame_id,
                                "visual_change": changed})
            self.log("effect", action=asdict(action), frame=self.frame_id, stalled=self.stalled)
            if (self.unchanged_waits >= UNCHANGED_WAIT_LIMIT and self.pending
                    and self.pending[0].kind == "wait"):
                self.log("sequence_cancelled", reason="observe_after_waits",
                         remaining=[asdict(a) for a in self.pending])
                self.pending.clear()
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
                 "actions.py", "client.py", "osworld.py", "surf.py", "maintenance.py"):
        path = Path(__file__).parent / name
        source.update(name.encode() + b"\0" + path.read_bytes())
    repair_config = asdict(repair) if repair else None
    key = sha256(json.dumps([goal, case_version, asdict(settings), repair_config, source.hexdigest()], sort_keys=True).encode()).hexdigest()
    identity = dict(method="SAGE 7.0", run_id=trace.run_id if trace else None, task_id=task_id,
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
