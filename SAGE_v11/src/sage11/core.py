"""Independent contracts and immutable collaboration graph for SAGE v11."""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from pathlib import Path


ROLES = ("converter", "planner", "solver", "monitor", "critic")


def unique_object(pairs):
    result={}
    for key,value in pairs:
        if key in result:
            raise ValueError('duplicate JSON field: '+key)
        result[key]=value
    return result


def object_reply(text):
    text = text.strip()
    if text.startswith("```") and text.endswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0]
    value = json.loads(text,object_pairs_hook=unique_object)
    if not isinstance(value, dict):
        raise ValueError("expected one JSON object")
    return value


def monitor_object(text):
    """Accept one complete trailing Monitor object, optionally preceded by plain narration."""
    text = text.strip()
    if "```" in text:
        parts = text.split("```")
        if len(parts) != 3 or parts[2].strip():
            raise ValueError("expected one final JSON block")
        prefix, fenced, _ = parts
        tag, newline, payload = fenced.partition("\n")
        if not newline or tag.strip().lower() not in {"", "json"}:
            raise ValueError("expected a JSON block")
    else:
        start = text.find("{")
        if start < 0:
            raise ValueError("missing Monitor JSON object")
        prefix, payload = text[:start], text[start:]
    if any(char in prefix for char in "{}[]"):
        raise ValueError("ambiguous Monitor reply")
    value = json.loads(payload, object_pairs_hook=unique_object)
    if not isinstance(value, dict):
        raise ValueError("expected one Monitor JSON object")
    return value


@dataclass(frozen=True)
class Settings:
    model: str = "glm-5.3-flash"
    max_tokens: int = 8192
    max_calls: int = 150
    max_actions: int = 50
    seconds: int = 7200
    request_timeout: int = 180
    reasoning_effort: str = "low"
    memory_mode: str = "semantic"

    def __post_init__(self):
        if self.memory_mode not in ("semantic", "v4"):
            raise ValueError("memory_mode must be semantic or v4")
        for name in ("max_tokens", "max_calls", "max_actions", "seconds", "request_timeout"):
            if type(getattr(self, name)) is not int or getattr(self, name) <= 0:
                raise ValueError("resource limits must be positive integers")
        if not self.model or self.reasoning_effort not in {"low", "medium", "high"}:
            raise ValueError("invalid model settings")


def merge_config(base, override):
    """Merge settings/repair fields; replace a complete graph; null disables repair.

    Neither input is mutated. Omitted limits retain the manifest's values.
    """
    result = {}
    for layer in (base, override):
        if not isinstance(layer, dict) or set(layer) - {"settings", "graph", "repair"}:
            raise ValueError("configuration requires settings, graph and/or repair objects")
        for section, value in layer.items():
            if section == "repair" and value is None:
                result[section] = None
            elif not isinstance(value, dict):
                raise ValueError(section + " configuration must be an object")
            elif section == "graph":
                result[section] = {key: list(path) if isinstance(path, list) else path
                                   for key, path in value.items()}
            else:
                result[section] = {**(result.get(section) or {}), **value}
    return result


@dataclass(frozen=True)
class Graph:
    """Event-conditioned edges with five permanent role nodes."""
    begin: tuple = ("converter", "planner", "solver")
    advance: tuple = ("monitor", "solver")
    recover: tuple = ("monitor", "solver")  # v4's selected, frozen c74de777 graph
    finish: tuple = ("critic",)

    def __post_init__(self):
        allowed = {"begin": {"converter", "planner", "solver"},
                   "advance": {"monitor", "planner", "solver"},
                   "recover": {"monitor", "planner", "solver"}, "finish": {"critic"}}
        for event, pool in allowed.items():
            path = getattr(self, event)
            if (not isinstance(path, tuple) or not path or len(set(path)) != len(path)
                    or set(path) - pool):
                raise ValueError("invalid graph path")
            if event == "finish":
                if path != ("critic",):
                    raise ValueError("Critic is required for completion")
            elif path[-1] != "solver":
                raise ValueError("action paths must end with Solver")
            elif event == "begin" and path[0] != "converter":
                raise ValueError("Converter must run first")
            elif event != "begin" and "monitor" not in path:
                raise ValueError("post-action paths require Monitor")
        if {r for p in asdict(self).values() for r in p} != set(ROLES):
            raise ValueError("all five roles must remain reachable")

    def to_dict(self):
        return {k: list(v) for k, v in asdict(self).items()}

    @property
    def identity(self):
        return sha256(json.dumps(self.to_dict(), sort_keys=True).encode()).hexdigest()

    @classmethod
    def from_dict(cls, value):
        if set(value) != {"begin", "advance", "recover", "finish"}:
            raise ValueError("all graph paths must be explicit")
        if any(not isinstance(v, list) for v in value.values()):
            raise ValueError("graph paths must be arrays")
        return cls(**{k: tuple(v) for k, v in value.items()})

    @classmethod
    def load(cls, path):
        value = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        return cls.from_dict(value.get("graph", value))


@dataclass(frozen=True)
class Reply:
    text: str
    input_tokens: int | None
    output_tokens: int | None
    finish: str = "stop"
    request_id: str | None = None
    model: str | None = None

    def __post_init__(self):
        for value in (self.input_tokens, self.output_tokens):
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError("invalid model usage")
