"""Five roles coordinated by a versioned conditional workflow."""
from collections import deque
from dataclasses import asdict
from functools import partial
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from time import monotonic

from PIL import Image, ImageChops, ImageStat
from .actions import parse_sequence
from .records import Trace, Result
from .session import Session, Halt
from .core import Settings, object_reply
from .workflow import Workflow, default_workflow
from .memory import Evidence, Goals
from .procedures import execute as execute_procedure, validate_reply as validate_local_reply, UnshownEvidence
from .interfaces import Environment, Model
from .roles import (normalize_reply, validate_converter,
                    validate_criteria, validate_review, EvidenceNeeded)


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
        self.archive = Evidence(graph.to_dict()['memory']['recent_frames'], graph.to_dict()['memory']['evidence_frames'])
        self.goals = Goals()
        self.contract = None
        self.plan = ""
        self.feedback = ""
        self.action_format_retry = False
        self.monitor_result = {}
        self.frame = None
        self.frame_id = ""
        self.stalled = 0
        self.visits = deque(maxlen=8)
        self.reviewed_action = None
        self.routes = []
        self.pending = deque()
        self.failed_routes = deque(maxlen=12)
        self.route_recoveries = 0
        self.criteria = {}
        self.blocked_at = None
        self.recovery = None
        self.critic_shown = set()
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
        evidence = images if images is not None else [("Current screen frame_id=" + self.frame_id, self.frame)]
        # Criteria must be derived independently of plans, claims and Monitor.
        independent = role == 'critic' and state.get('phase') == 'criteria'
        state = {**self.planning_state(role), **state} if role != 'repair' and not independent else dict(state)
        state['strategy'] = {} if independent else self.graph.to_dict()['strategies'].get(role, {})
        self.log('policy_context', policy_id=self.graph.identity, role=role,
                 strategy=bool(state['strategy']), fields=sorted(state),
                 state_sha256=sha256(json.dumps(state,sort_keys=True).encode()).hexdigest())
        if role == 'repair' or independent:
            return self.session.request(role, state, evidence)
        available=dict(self.archive)
        available[self.frame_id]=self.frame
        selected={sha256(png).hexdigest():png for _,png in evidence}
        context=dict(state=dict(state),images=selected,artifacts={},changed=False)
        def record(event,**values):
            self.log(event,policy_id=self.graph.identity,role=role,**values)
        def payload(ctx):
            return {**ctx['state'], 'local_artifacts':ctx['artifacts'],
                    'available_frames':list(available), 'observed_frame_ids':list(ctx['images']),
                    'current_frame_id':self.frame_id}
        def pictures(ctx):
            return [('Current screen frame_id='+k if k==self.frame_id else 'Retrieved screen '+k,png)
                    for k,png in ctx['images'].items()]
        def operation(op,ctx):
            request={**payload(ctx),'_local_operation':op,'local_role':role}
            if op=='reason':request.pop('available_frames',None)
            if op=='revise_goals':
                # ID ownership is mandatory for this operation, irrespective of memory selection.
                request['checkpoints']=self.goals.payload()
            raw=self.session.request(role,request,pictures(ctx))
            try:
                value=validate_local_reply(op,raw,set(ctx['images']),set(available))
            except UnshownEvidence as exc:
                ctx['images']={k:available[k] for k in exc.frames}
                ctx['images'][self.frame_id]=self.frame
                record('local_evidence_requested',operation=op,frames=list(exc.frames))
                request={**payload(ctx),'_local_operation':op,'local_role':role,
                         'protocol_feedback':'The previous diagnosis cited images not attached to that request. '
                         'Those retained images are now attached. Re-evaluate from their pixels and the current screen; '
                         'return a fresh diagnosis with citations only from observed_frame_ids.'}
                request.pop('available_frames',None)
                value=validate_local_reply(op,self.session.request(role,request,pictures(ctx)),
                                           set(ctx['images']),set(available))
                record('local_evidence_rechecked',operation=op,frames=list(ctx['images']))
            if op=='reason':ctx['artifacts']['diagnosis']=value
            elif op=='select_evidence':
                # Retain the live frame; selected evidence is always read before being cited.
                ctx['images']={k:available[k] for k in value['frames']}
                ctx['images'][self.frame_id]=self.frame
                ctx['artifacts']['evidence_selection']=value
            elif op=='revise_goals':
                revision=self.goals.revise(value['operations'],self.archive)
                ctx['changed']=ctx['changed'] or revision['changed']
                ctx['state']['checkpoints']=self.goals.payload()
                ctx['artifacts']['goal_revision']=value
                record('goal_revision',operations=value['operations'],**revision)
            record('local_operation',operation=op,output=value,shown_frames=list(ctx['images']))
        def final(ctx):
            actual=payload(ctx)
            if role=='critic':self.critic_shown=set(ctx['images'])
            record('local_invoke',shown_frames=list(ctx['images']),artifacts=list(ctx['artifacts']))
            return self.session.request(role,actual,pictures(ctx))
        def signals(ctx):
            return {**self.signals(), 'has_diagnosis':'diagnosis' in ctx['artifacts'],
                    'has_evidence':any(k!=self.frame_id for k in ctx['images']),
                    'goals_changed':ctx['changed'],'review_phase':state.get('phase')=='review'}
        return execute_procedure(self.graph.to_dict()['procedures'][role],context,signals,operation,final,record)

    def structured(self, role, state, validate, images=None):
        format_attempts = 0
        evidence_requests = 0
        while format_attempts < 2:
            raw = ''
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
            except EvidenceNeeded as exc:
                retained = dict(self.archive)
                retained[self.frame_id] = self.frame
                evidence_requests += 1
                existing = [sha256(png).hexdigest() for _, png in (images or [])]
                names = list(dict.fromkeys([self.frame_id] + existing + list(exc.frames)))
                if evidence_requests > 4 or len(names) > 5:
                    raise Halt('unverified', 'Critic evidence retrieval budget exhausted')
                if any(name not in retained for name in names):
                    raise Halt('protocol_error', 'unknown requested evidence frame')
                images = [('Evidence '+name, retained[name]) for name in names]
                state = {**state, 'observed_frame_ids':names,
                         'format_feedback':'Actual evidence pixels are now attached. Re-evaluate all checks; cite only attached frame IDs.'}
                if hasattr(validate, 'keywords') and 'shown_frames' in validate.keywords:
                    validate.keywords['shown_frames'].clear()
                    validate.keywords['shown_frames'].update(names)
                self.log('critic_evidence_requested', frames=names)
                continue
            except (ValueError, TypeError, KeyError) as exc:
                format_attempts += 1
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
        self.goals.initialize(self.contract["obligations"])
        self.log("contract", value=self.contract)

    def planning_state(self, role='solver'):
        values = {'task': {'original_task': self.goal, 'contract': self.contract},
                  'plan': {'plan': self.plan}, 'recent': {'recent': list(self.recent)},
                  'monitor': {'monitor': self.monitor_result},
                  'subgoals': {'checkpoints': self.goals.payload()},
                  'failures': {'feedback': self.feedback, 'failed_routes': list(self.failed_routes)}}
        state = dict(values['task'])
        for key in self.graph.to_dict()['memory']['context'][role]:
            state.update(values[key])
        return state

    def plan_route(self):
        if self.pending:
            self.log('sequence_cancelled',remaining=[asdict(a) for a in self.pending],reason='replanning')
            self.pending.clear()
        state = self.planning_state("planner")
        state['checkpoints'] = self.goals.payload()
        route = self.request("planner", state).strip()
        if not route:
            raise Halt("protocol_error", "Planner returned an empty route")
        self.plan = route
        self.log("plan", value=route)

    def monitor(self):
        state = self.planning_state('monitor')
        state.update(checkpoints=self.goals.payload(), latest=self.recent[-1] if self.recent else None)
        state['instruction'] = ('Update existing goal IDs only. Return progress/replan/evidence/checkpoints; '
                                'each checkpoint contains id/status/evidence. Do not create or rename IDs.')
        self.monitor_result = self.structured('monitor', state, self.goals.validate)
        changed = self.goals.update(self.monitor_result['checkpoints'], self.frame_id, self.frame,
                                    self.archive, observation=self.result.actions)
        self.log('subgoals', items=self.goals.payload(), semantic_change=changed, idle=self.goals.idle)

    def signals(self):
        threshold=self.graph.to_dict()['signals']['idle_threshold']
        return dict(replan=bool(self.monitor_result.get('replan')) or self.goals.idle >= threshold,
                    no_progress=self.goals.idle >= threshold,
                    evidence_missing=any(p['status'] != 'done' or p['frame'] not in dict(self.archive)
                                         for p in self.goals.items.values()),
                    blocked=any(p['status'] == 'blocked' for p in self.goals.items.values()))

    def schedule(self, trigger):
        path = []
        def invoke(role):
            path.append(role)
            {'converter': self.convert, 'planner': self.plan_route, 'monitor': self.monitor}[role]()
        self.graph.dispatch(trigger, self.signals, invoke, self.log)
        path.append('solver')
        self.routes.append((trigger, tuple(path)))
        self.log('graph_path', trigger=trigger, path=path, policy_id=self.graph.identity)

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
        for attempt in range(2):
            repaired = False
            from_queue=bool(self.pending)
            try:
                if self.pending:
                    action=self.pending.popleft()
                else:
                    raw = self.request("solver", {**self.planning_state(), "format_feedback": self.feedback,
                                                   "action_format_retry": self.action_format_retry})
                    sequence = parse_sequence(raw, self.frame)
                    self.action_format_retry = False
                    action=sequence[0]
                    self.pending.extend(sequence[1:])
                    if len(sequence)>1:
                        self.log('action_sequence',actions=[asdict(a) for a in sequence])
            except ValueError as exc:
                self.log("invalid_action", reason=str(exc), source_request=self.result.calls, text=raw)
                self.action_format_retry = True
                self.feedback = (str(exc) + ". Return exactly one JSON GUI action with kind and args, without fences. "
                                 "Include explicit coordinates or keys. Narration alone cannot be executed.")
                action = None
                if self.recovery:
                    action = self.recovery.repair(raw, str(exc), self.frame_id, self.frame, self.result.calls,
                                                  self.request_repair)
                if action is None:
                    continue
                repaired = True
                self.action_format_retry = False
            try:
                if self.repeated(action):
                    self.feedback = "Repeated control blocked on a recurring screen. Select a different route."
                    self.log("repeat_blocked", action=asdict(action), frame=self.frame_id)
                    self.failed_routes.append(dict(action=asdict(action),frame=self.frame_id,reason=self.feedback))
                    if self.route_recoveries>=2:
                        raise Halt('stalled','two recovery routes failed to avoid repeated controls')
                    self.route_recoveries+=1
                    self.observe()
                    self.pending.clear()
                    self.schedule("recover")
                    return self.solve()
                if repaired:
                    self.result.repaired_actions += 1
                    self.log("repair_accepted", action=asdict(action), frame=self.frame_id)
                return action
            except ValueError as exc:
                self.feedback = str(exc)
                self.log("invalid_action", reason=str(exc))
        raise Halt("protocol_error", "two invalid action proposals")

    def critique(self, answer, *, failure=False):
        mode='infeasibility' if failure else 'completion'
        review_key=(self.result.actions,mode)
        if self.reviewed_action == review_key:
            raise Halt("blocked" if failure else "unverified", "terminal claim resubmitted without a GUI check")
        self.reviewed_action = review_key
        self.observe()
        self.graph.dispatch("finish", self.signals, lambda role: None, self.log)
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
                 "observed_frame_ids":[self.frame_id], "milestones":self.goals.payload()}
        shown_frames={self.frame_id}
        def check(value):
            validate_review(value,criterion_count=len(self.criteria[mode]),available_frames=archive,
                            shown_frames=self.critic_shown,current_frame=self.frame_id, mode=mode)
        verdict = self.structured("critic", state, check)
        for inspection in range(4):
            if 'inspect' not in verdict:
                break
            name = verdict['inspect']
            shown_frames.add(name)
            state['observed_frame_ids'] = sorted(shown_frames)
            state['instruction'] = 'Review the attached evidence and all original criteria; inspect only if still necessary.'
            pictures = [('Current screen frame_id='+f if f == self.frame_id else 'Archived screen '+f,
                         self.frame if f == self.frame_id else archive[f]) for f in sorted(shown_frames)]
            verdict = self.structured('critic', state, check, pictures)
        if 'inspect' in verdict:
            raise Halt('unverified', 'Critic evidence inspection budget exhausted')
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
                self.schedule("recover")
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
            stagnant = similar(old, current) or any(similar(v, current) for v in self.visits)
            self.stalled = self.stalled + 1 if stagnant else 0
            self.visits.append(current)
            if not stagnant:
                self.route_recoveries=0
            self.recent.append({"action": asdict(action), "frame": self.frame_id,
                                "visual_change": not similar(old, current)})
            self.log("effect", action=asdict(action), frame=self.frame_id, stalled=self.stalled)
            if self.result.actions < self.settings.max_actions and not self.pending:
                thresholds=self.graph.to_dict()['signals']
                self.schedule("recover" if self.stalled >= thresholds['visual_threshold'] or
                              self.goals.idle >= thresholds['idle_threshold'] else "advance")
        if self.pending:
            self.log('sequence_cancelled',reason='action_limit',remaining=[asdict(a) for a in self.pending])
        raise Halt("action_limit", "GUI action budget exhausted")


def run(goal: str, env: Environment, model: Model, *, graph=None, settings=None, trace=None, task_id=None,
        split="test", case_version=None, repair=None) -> Result:
    if not isinstance(goal, str) or not goal.strip() or split not in {"train", "validation", "test"}:
        raise ValueError("invalid task or split")
    if split != "test" and (not case_version or not task_id):
        raise ValueError("learning runs require a task ID and environment/model revision")
    graph, settings = graph or default_workflow(), settings or Settings()
    if not isinstance(graph, Workflow):
        raise TypeError("SAGE_v6 requires a Workflow candidate")
    if repair is not None and trace is None:
        raise ValueError("action repair requires a trace directory for the experimental records")
    if getattr(model, "settings", settings) != settings:
        raise ValueError("controller and model settings differ")
    episode = Episode(goal, env, model, graph, settings, trace, repair)
    source = sha256()
    for name in ("runtime.py", "session.py", "records.py", "core.py", "roles.py", "interfaces.py",
                 "actions.py", "client.py", "osworld.py", "surf.py", "maintenance.py", "workflow.py", "memory.py", "procedures.py", "strategies.py"):
        path = Path(__file__).parent / name
        source.update(name.encode() + b"\0" + path.read_bytes())
    repair_config = asdict(repair) if repair else None
    key = sha256(json.dumps([goal, case_version, asdict(settings), repair_config, source.hexdigest()], sort_keys=True).encode()).hexdigest()
    identity = dict(method="SAGE_v6", run_id=trace.run_id if trace else None, task_id=task_id,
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
