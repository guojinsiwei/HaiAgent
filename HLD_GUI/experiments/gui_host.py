"""Experimental GUI host with fixed roles, bounded task memory and one GUI executor."""
from dataclasses import asdict
import base64
import hashlib
from io import BytesIO
from pathlib import Path
from time import monotonic, time
from uuid import uuid4

from hld_gui import Observation, RoleReply, Usage
from hld_gui.schema import SIGNALS, canonical
from role_protocol import (COMMON, PROMPTS, ROLE_FIELDS, parse_json, normalize_role,
                           validate_role, validate_action, action_specification,
                           role_prompt, role_response_format)
from task_memory import TaskMemory


def append(path, value):
    with Path(path).open("a", encoding="utf-8") as stream:
        stream.write(canonical(value) + "\n")


class ModelFailure(RuntimeError):
    def __init__(self, kind, usage):
        self.usage = usage
        super().__init__(kind)


class RecordedClient:
    """One request ledger for an injected SDK; no request or action retries."""
    def __init__(self, sdk, path):
        if sdk.max_retries != 0:
            raise ValueError("SDK retries must be zero")
        self.sdk, self.path = sdk, Path(path)
        self.usage = Usage(0, 0)
        self.calls = 0
        self.cached_tokens = 0
        self.unknown = 0

    def create(self, *, category, **kwargs):
        request_id = uuid4().hex
        try:
            append(self.path, dict(event="request", id=request_id, category=category,
                                   model=kwargs.get("model"), time=time()))
        except OSError as exc:
            raise ModelFailure("request_record:" + type(exc).__name__, Usage(0, 0)) from None
        self.calls += 1
        start = monotonic()
        try:
            response = self.sdk.chat.completions.create(**kwargs)
        except Exception as exc:
            self.unknown += 1
            self.usage = Usage(None, None)
            self.cached_tokens = None
            try:
                append(self.path, dict(event="error", id=request_id, category=category,
                                       kind=type(exc).__name__, usage=None))
            except OSError:
                pass  # The request receipt remains; its outcome stays explicitly unknown.
            raise ModelFailure("model_transport:" + type(exc).__name__, Usage(None, None)) from None
        raw = getattr(response, "usage", None)
        incoming, outgoing = getattr(raw, "prompt_tokens", None), getattr(raw, "completion_tokens", None)
        usage = Usage(incoming if type(incoming) is int and incoming >= 0 else None,
                      outgoing if type(outgoing) is int and outgoing >= 0 else None)
        details = getattr(raw, "prompt_tokens_details", None)
        cached = getattr(details, "cached_tokens", None)
        if type(cached) is not int or cached < 0 or usage.input_tokens is None or cached > usage.input_tokens:
            cached = None
        self.cached_tokens = self.cached_tokens + cached if self.cached_tokens is not None and cached is not None else None
        self.usage = Usage(
            self.usage.input_tokens + incoming if self.usage.input_tokens is not None and usage.input_tokens is not None else None,
            self.usage.output_tokens + outgoing if self.usage.output_tokens is not None and usage.output_tokens is not None else None)
        self.unknown += int(not usage.known)
        try:
            append(self.path, dict(event="response", id=request_id, category=category,
                provider_id=getattr(response, "id", None), usage=asdict(usage), cached_tokens=cached,
                seconds=monotonic()-start,
                finish_reasons=[getattr(c, "finish_reason", None) for c in getattr(response, "choices", [])]))
        except OSError as exc:
            raise ModelFailure("response_record:" + type(exc).__name__, usage) from None
        if not usage.known:
            raise ModelFailure("model_unknown_usage", usage)
        return response, usage


class GUIHost:
    def __init__(self, environment, task, observation, client, config, output, action_space,
                 protocol_guard=None):
        self.env, self.task, self.client, self.config = environment, task, client, config
        self.output, self.action_space = Path(output), action_space
        self.protocol_guard = protocol_guard
        self.revision, self.steps, self.claimed = 0, 0, False
        self.signals = {key: False for key in SIGNALS}
        self.history, self.previous_image, self.current_image = [], None, None
        self.protocol_retries = config.get("role_protocol_retries", 1)
        if type(self.protocol_retries) is not int or not 0 <= self.protocol_retries <= 1:
            raise ValueError("At most one method protocol recheck is supported")
        self.output_mode = config.get("role_output_mode", "json_object")
        if self.output_mode not in {"text", "json_object", "json_schema"}:
            raise ValueError("Unknown role output mode")
        self.memory = TaskMemory(task["id"], enabled=config.get("task_memory_enabled", True),
            max_items=config.get("memory_capacity", 32), recall_limit=config.get("memory_recall", 4),
            sink=lambda event: append(self.output / "experience.jsonl", event))
        self._context = {}
        self._capture(observation)

    def _capture(self, observation):
        raw = observation["screenshot"]
        if not isinstance(raw, bytes) or not raw.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Expected a complete PNG observation")
        from PIL import Image
        try:
            with Image.open(BytesIO(raw)) as image:
                dimensions = image.size
                image.verify()
            with Image.open(BytesIO(raw)) as image:
                image.load()
        except Exception as exc:
            raise ValueError("Invalid or truncated PNG observation") from exc
        self.previous_image, self.current_image = self.current_image, raw
        path = self.output / f"screen-{self.revision:04d}.png"
        path.write_bytes(raw)
        self.signals["no_progress"] = self.previous_image == raw and self.steps > 0
        self.data = dict(frame_id=f"F{self.revision}", screenshot=path.name,
            screenshot_sha256=hashlib.sha256(raw).hexdigest(), screen_size=list(dimensions),
            recent_actions=self.history[-8:])
        self.memory.observe(self.revision, self.data)

    def observe(self):
        return Observation(self.task["id"], self.task["instruction"], self.revision,
                           {**self.signals, "completion_claimed": self.claimed}, self.data)

    def _experience(self, request):
        query = request.observation.task + " " + canonical({
            key: item.value for key, item in request.artifacts.items()
            if key in {"plan", "assessment"}})
        context = self.memory.context(query, self.revision, prefer_active=request.role == "solver",
            visible_frame_ids=None if request.role == "monitor" else [f"F{self.revision}"])
        if request.role == "solver":
            # Execution consumes only experience explicitly reviewed by Planner.
            ids = {m["id"] for m in (context.get("route") or {}).get("memory_use", [])}
            context["records"] = [m for m in context["records"] if m["id"] in ids]
        if request.role != "monitor":
            context["visible_frames"] = [f"F{self.revision}"]
            context["pending_transitions"] = []
        if request.role not in {"planner", "solver", "monitor"}:
            return {}
        return context

    def _validate(self, role, text, context):
        value = normalize_role(role, parse_json(text), self.action_space, self.data["screen_size"],
                               memory=self.memory.enabled, context=context)
        if self.memory.enabled and role == "planner":
            self.memory.review(value["memory_review"], [m["id"] for m in context["records"]],
                               self.revision, commit=False)
        if self.memory.enabled and role == "monitor":
            transitions = context["pending_transitions"]
            expected = {t["id"] for t in transitions}
            if {o["transition_id"] for o in value["observations"]} != expected:
                raise ValueError("Monitor must review each shown transition, using unknown when uncertain")
            self.memory.admit(value["observations"], visible_transition_ids=list(expected),
                              revision=self.revision, commit=False)
            bound = {t["id"] for t in transitions if t["memory_use"]}
            conflict = any(o["outcome"] == "contradicted" and o["transition_id"] in bound
                           for o in value["observations"])
            # This signal is derived from the reviewed transition and its actual
            # bindings. A redundant model flag cannot override that provenance.
            value["signals"]["experience_conflict"] = conflict
        return value

    def _spent(self, before):
        current = self.client.usage
        return Usage(None if current.input_tokens is None or before.input_tokens is None
                     else current.input_tokens - before.input_tokens,
                     None if current.output_tokens is None or before.output_tokens is None
                     else current.output_tokens - before.output_tokens)

    def _request(self, request):
        if (request.observation.task_id != self.task["id"]
                or request.observation.task != self.task["instruction"]):
            raise ModelFailure("wrong_task", Usage(0, 0))
        if request.observation.revision != self.revision or request.observation.data != self.data:
            raise ModelFailure("stale_observation", Usage(0, 0))
        context = self._experience(request)
        self._context = context
        system = role_prompt(request.role, self.action_space, memory=self.memory.enabled, context=context)
        content = [{"type": "text", "text": canonical(dict(original_task=request.observation.task))},
                   {"type": "text", "text": canonical(dict(revision=self.revision,
                    observation=request.observation.data, signals=dict(request.observation.signals),
                    artifacts={k: asdict(v) for k, v in request.artifacts.items()}, experience=context))}]
        if request.role != "converter":
            images = ([self.previous_image] if request.role == "monitor" and self.previous_image else []) + [self.current_image]
            for raw in images:
                content.append({"type": "image_url", "image_url": {
                    "url": "data:image/png;base64," + base64.b64encode(raw).decode("ascii")}})
        formatting = role_response_format(request.role, self.action_space, mode=self.output_mode,
            memory=self.memory.enabled, visible_memory_ids=tuple(m["id"] for m in context.get("records", [])),
            visible_transition_ids=tuple(t["id"] for t in context.get("pending_transitions", [])),
            visible_frame_ids=tuple(context.get("visible_frames", [])))
        before = self.client.usage
        guard_client = getattr(self.protocol_guard, "client", None)
        guard_calls_before = getattr(guard_client, "calls", 0)
        guard_used, last_error, text = False, None, None
        for attempt in range(self.protocol_retries + 1):
            timeout = min(self.config.get("request_timeout", 180), request.deadline - monotonic())
            if timeout <= 0:
                raise ModelFailure("task_deadline", self._spent(before))
            if self.client.calls >= self.config.get("max_calls", 150):
                raise ModelFailure("api_call_limit", self._spent(before))
            messages = [{"role": "system", "content": system}, {"role": "user", "content": content}]
            if attempt:
                # Only a method call can supply missing intent; maintenance is format-only.
                messages.append({"role": "user", "content": canonical(dict(
                    protocol_error=last_error[:512], rejected_reply_excerpt=(text or "")[:4096],
                    instruction="Recheck the same observation and return one complete role JSON. "
                                "No GUI action from the rejected reply has been executed."))})
            # Transport/unknown usage errors propagate directly: never replay them.
            response, call_usage = self.client.create(category="role:" + request.role,
                model=self.config["model"], temperature=self.config.get("temperature", 0),
                reasoning_effort=self.config.get("reasoning_effort", "low"),
                max_tokens=self.config.get("max_tokens", 4096), timeout=timeout,
                messages=messages, **({"response_format": formatting} if formatting else {}))
            text = response.choices[0].message.content if len(response.choices) == 1 else None
            append(self.output / "responses.jsonl", dict(role=request.role, revision=self.revision,
                attempt=attempt, text=text, usage=asdict(call_usage)))
            try:
                if len(response.choices) != 1 or response.choices[0].finish_reason != "stop" or not isinstance(text, str):
                    raise ValueError("Incomplete role response")
                return self._validate(request.role, text, context), self._spent(before)
            except (ValueError, TypeError) as exc:
                last_error = str(exc)
            if (self.protocol_guard is not None and not guard_used and isinstance(text, str)
                    and len(response.choices) == 1 and response.choices[0].finish_reason == "stop"):
                corrected = None
                calls_before_repair = getattr(guard_client, "calls", 0)
                try:
                    corrected = self.protocol_guard.repair(request.role, text, last_error,
                        action_space=self.action_space, screen_size=self.data["screen_size"],
                        deadline=request.deadline, memory=self.memory.enabled, context=context)
                    value = self._validate(request.role, corrected, context)
                    append(self.output / "protocol-guard.jsonl", dict(role=request.role,
                        revision=self.revision, reason=last_error, original=text, corrected=corrected))
                    return value, self._spent(before)
                except Exception as repair:
                    corrected = getattr(repair, "corrected", corrected)
                    append(self.output / "protocol-guard.jsonl", dict(role=request.role,
                        revision=self.revision, reason=last_error, original=text, corrected=corrected,
                        repair_error=type(repair).__name__ + ":" + str(repair)))
                    if getattr(getattr(self.protocol_guard, "client", None), "unknown", 0):
                        raise ModelFailure("protocol_guard_unknown", self._spent(before)) from None
                finally:
                    # A local eligibility rejection sent no maintenance request.
                    # The method's corrected reply can still use the one API slot.
                    guard_used = guard_used or getattr(guard_client, "calls", 0) > calls_before_repair
            append(self.output / "protocol-recheck.jsonl", dict(role=request.role, revision=self.revision,
                attempt=attempt, error=last_error, retry=attempt < self.protocol_retries))
        guard_called = getattr(guard_client, "calls", 0) > guard_calls_before
        append(self.output / "protocol-exhaustion.jsonl", dict(role=request.role,
            revision=self.revision, error=last_error, reply=text, context=context,
            method_attempts=self.protocol_retries + 1, maintenance_called=guard_called))
        raise ModelFailure("protocol_guard_exhausted" if guard_called else "role_protocol_exhausted",
                           self._spent(before))

    def invoke(self, request):
        value, usage = self._request(request)
        if monotonic() >= request.deadline:
            raise ModelFailure("task_deadline", usage)
        signals, accepted = {}, None
        if request.role == "planner" and self.memory.enabled:
            self.memory.review(value["memory_review"], [m["id"] for m in self._context["records"]],
                               self.revision)
        elif request.role == "monitor":
            signals = dict(value["signals"])
            if self.memory.enabled:
                bound = {t["id"] for t in self._context["pending_transitions"] if t["memory_use"]}
                signals["experience_conflict"] = any(
                    o["outcome"] == "contradicted" and o["transition_id"] in bound
                    for o in value["observations"])
                signals["replan_requested"] = signals.get("replan_requested", False) or any(
                    o["outcome"] in {"no_progress", "contradicted"} for o in value["observations"])
                self.memory.admit(value["observations"],
                    visible_transition_ids=[t["id"] for t in self._context["pending_transitions"]],
                    revision=self.revision)
                # Publish the same grounded signals in the artifact and graph state.
                value["signals"] = signals
            self.signals.update(signals)
        elif request.role == "solver":
            self.claimed = value["complete"]
            if self.claimed:
                observation = self.env.observe()
                self.revision += 1
                self._capture(observation)
            else:
                if self.steps >= self.config.get("max_steps", 40):
                    raise ModelFailure("step_limit", usage)
                action = value["action"]
                before_revision = self.revision
                append(self.output / "actions.jsonl", dict(event="intent", revision=self.revision, action=action))
                observation = self.env.step(action)
                self.steps += 1
                self.history.append(dict(action=action, reason=value["reason"]))
                append(self.output / "actions.jsonl", dict(event="acknowledged", revision=self.revision, step=self.steps))
                self.revision += 1
                self._capture(observation)
                self.memory.record_transition(before_revision, self.revision, action, value["reason"])
        elif request.role == "critic":
            accepted = value["accepted"]
            if not accepted:
                self.claimed = False
                self.signals["replan_requested"] = True
                self.signals["evidence_missing"] = True
                self.revision += 1
                self._capture(self.env.observe())
        return RoleReply(value, request.observation.revision, usage, signals, accepted)
