"""Independent contracts and immutable collaboration graph for SAGE_v5."""
from dataclasses import asdict, dataclass
from copy import deepcopy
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
    """Read one unambiguous JSON object; prose and non-JSON code are not executed."""
    import re
    text = text.strip()
    try:
        exact = json.loads(text, object_pairs_hook=unique_object)
    except json.JSONDecodeError:
        pass
    else:
        if not isinstance(exact, dict):
            raise ValueError('expected one JSON object')
        return exact
    if '```' in text:
        blocks = list(re.finditer(r'```([^\n]*)\n(.*?)```', text, re.S))
        if len(blocks)*2 != text.count('```'):
            raise ValueError('unclosed structured reply fence')
        pieces = [m.group(2) for m in blocks if m.group(1).strip().lower() in {'json', ''}]
        pieces.append(re.sub(r'```[^\n]*\n.*?```', '', text, flags=re.S))
    else:
        pieces = [text]
    decoder = json.JSONDecoder(object_pairs_hook=unique_object)
    values = []
    for piece in pieces:
        cursor = 0
        while cursor < len(piece):
            start = piece.find('{', cursor)
            if start < 0:
                break
            # Malformed JSON and duplicate fields must remain errors.
            value, end = decoder.raw_decode(piece, start)
            if not isinstance(value, dict):
                raise ValueError('expected JSON object')
            values.append(value)
            cursor = end
    if len(values) != 1:
        raise ValueError('expected exactly one unambiguous JSON object')
    return values[0]


@dataclass(frozen=True)
class Settings:
    model: str = "glm-5.3-flash"
    max_tokens: int = 8192
    max_calls: int = 150
    max_actions: int = 50
    seconds: int = 7200
    request_timeout: int = 180
    reasoning_effort: str = "low"

    def __post_init__(self):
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
                result[section] = deepcopy(value)
            else:
                result[section] = {**(result.get(section) or {}), **value}
    return result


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
