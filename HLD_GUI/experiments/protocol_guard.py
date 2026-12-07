"""Experiment-side protocol guard with its own accounting ledger.

The guard rewrites one malformed role reply before any GUI effect. Its calls and
tokens are maintenance expenditure and never enter HLD_GUI Evaluation.usage.
"""
from dataclasses import asdict
from time import monotonic

from role_protocol import (action_specification, context_options, parse_json, role_schema,
                           role_response_format, normalize_representation, normalize_role)
from hld_gui.schema import canonical


class ProtocolRepairError(ValueError):
    def __init__(self, message, corrected):
        super().__init__(message)
        self.corrected = corrected


def _solver_intent(value, action_space, screen_size):
    validated = normalize_role("solver", {"reason": "format validation",
        "action": value.get("action"), "complete": value.get("complete")},
        action_space, screen_size)
    return {key: validated[key] for key in ("action", "complete")}


def _require_content(value, schema):
    """Formatting repair cannot supply omitted decisions or required evidence."""
    if schema.get("type") == "object" and isinstance(value, dict):
        if not set(schema.get("required", ())) <= value.keys():
            raise ValueError("Missing role content requires a method recheck")
        for key, item in value.items():
            if key in schema["properties"]:
                _require_content(item, schema["properties"][key])
    elif schema.get("type") == "array" and isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            raise ValueError("Missing role content requires a method recheck")
        for item in value:
            _require_content(item, schema["items"])


class ProtocolGuard:
    def __init__(self, client, config):
        self.client, self.config = client, config
        self.interventions = 0

    @property
    def accounting(self):
        return dict(api_calls=self.client.calls, usage=asdict(self.client.usage),
                    cached_input_tokens=self.client.cached_tokens,
                    unknown_requests=self.client.unknown, interventions=self.interventions)

    def repair(self, role, original, error, *, action_space, screen_size, deadline,
               memory=False, context=None):
        if type(original) is not str:
            raise ValueError("Unsupported protocol repair")
        options = dict(memory=memory, **context_options(context))
        schema = role_schema(role, action_space, **options)
        raw = parse_json(original)
        if any(key in raw for key in ("actions", "tool_calls", "function_call")):
            raise ValueError("Ambiguous behavior requires a method recheck")
        source = normalize_representation(role, raw, action_space, memory=memory, context=context)
        _require_content(source, schema)
        if role == "critic" and source.get("accepted") is True and (
                not source.get("evidence") or source.get("missing")):
            raise ValueError("Accepted completion needs evidence and no missing requirements")
        # Compare representations using the same lossless adapter as the host.
        # A malformed source need not already pass the full output validator;
        # the repaired output must preserve its decisions and then pass it.
        protected = {key: source[key] for key in schema["required"]
                     if not (role == "solver" and key == "reason")}
        if role == "solver":
            protected.update(_solver_intent(source, action_space, screen_size))
        timeout = min(self.config.get("protocol_guard_timeout", 90), deadline - monotonic())
        if timeout <= 0:
            raise TimeoutError("Protocol guard deadline")
        system = (
            "Rewrite a malformed GUI-agent role reply as one valid JSON object. Preserve its stated "
            "intent and evidence; do not solve the task again, add facts, change coordinates, or add "
            "an action. Do not invent missing memory decisions, evidence or observations. "
            "Structured plan steps may be serialized as JSON strings preserving every key and value. "
            "Use each key once. Role=" + role + ". Output must match this shared role schema: "
            + canonical(schema) + ". "
            + ("For solver, use the flat action protocol with only these actions/parameters: "
               + canonical(action_specification(action_space))
               + ", screen_size=" + canonical(screen_size)
               + ". Triple click uses CLICK with num_clicks=3. " if role == "solver" else "")
            + "Output JSON only."
        )
        response_format = role_response_format(role, action_space,
            mode=self.config.get("protocol_guard_response_format", "json_object"), **options)
        response, _ = self.client.create(category="maintenance:protocol_guard", model=self.config["model"],
            temperature=0, reasoning_effort=self.config.get("protocol_guard_reasoning_effort", "low"),
            max_tokens=self.config.get("protocol_guard_max_tokens", 1024), timeout=timeout,
            **({"response_format": response_format} if response_format else {}),
            messages=[{"role": "system", "content": system}, {"role": "user", "content":
                canonical(dict(validation_error=error, malformed_reply=original))}])
        choices = [{"finish_reason": getattr(choice, "finish_reason", None),
                    "text": getattr(getattr(choice, "message", None), "content", None)}
                   for choice in response.choices]
        corrected = choices[0]["text"] if len(choices) == 1 else choices
        if (len(choices) != 1 or choices[0]["finish_reason"] != "stop"
                or not isinstance(corrected, str)):
            raise ProtocolRepairError("Incomplete protocol repair", corrected)
        try:
            repaired = normalize_representation(role, parse_json(corrected), action_space,
                                                memory=memory, context=context)
            if role == "solver":
                repaired.update(_solver_intent(repaired, action_space, screen_size))
            if any(field not in repaired or canonical(repaired[field]) != canonical(value)
                   for field, value in protected.items()):
                raise ValueError("Protocol guard changed decision content")
            normalize_role(role, repaired, action_space, screen_size, memory=memory, context=context)
        except (ValueError, TypeError) as exc:
            raise ProtocolRepairError(str(exc), corrected) from exc
        self.interventions += 1
        return corrected
