"""Bounded API action-format recovery and exportable experimental evidence."""
import argparse
import ast
from dataclasses import asdict, dataclass
import json
import os
import re
from pathlib import Path

from .actions import Action, FIELDS, parse, validate
from .core import object_reply, unique_object
from .roles import normalize_reply


def recovery_intent(raw, screenshot):
    """Read explicit literal intent through common wire spelling variations only."""
    if len(re.findall(r'```[^\n]*\n(.*?)```',raw,re.S))>1:
        raise ValueError('ambiguous multiple action blocks')
    if 'computer.terminate' in raw and re.search(r'pyautogui\.',raw):
        raise ValueError('mixed terminal and GUI actions')
    try:
        return original_intent(raw, screenshot)
    except ValueError:
        pass
    blocks = re.findall(r"```[^\n]*\n(.*?)```",raw,re.S)
    text = '\n'.join(blocks) if blocks else raw
    aliases = {'right_click':'rightClick','double_click':'doubleClick','triple_click':'tripleClick','wait':'sleep'}
    lines = []
    for line in text.splitlines():
        if re.match(r'\s*import\s',line):
            try:
                imports=ast.parse(line).body
            except SyntaxError as exc:
                raise ValueError('invalid repair import') from exc
            if any(not isinstance(node,ast.Import) or any(n.name not in {'pyautogui','time'} or n.asname for n in node.names) for node in imports):
                raise ValueError('unsupported import cannot be removed during repair')
        if re.match(r'\s*(?:if|elif|else|for|while|try|except|finally|with|def|class|match)\b',line,re.I):
            raise ValueError('control flow cannot be removed during format repair')
        if re.match(r'\s*(?:from\s|import\s+(?!pyautogui\b|time\b)|[A-Za-z_]\w*\.\w+\()',line) and not re.match(r'\s*(?:pyautogui|computer|time)\.',line):
            raise ValueError('non-GUI statements cannot be removed during format repair')
        # Strip prose preceding an explicit GUI namespace; never execute that prose.
        match = re.search(r'(?:pyautogui\.|computer\.|time\.sleep\()',line)
        if match:
            line = line[match.start():]
        elif not re.match(r'\s*(?:click|doubleClick|rightClick|tripleClick|hotkey|press|write|scroll|moveTo)\(',line):
            continue
        elif re.match(r'\s*\w+\(',line):
            line = 'pyautogui.'+line.strip()
        try:
            nodes = ast.parse(line).body
        except SyntaxError:
            continue
        for node in nodes:
            call = node.value if isinstance(node,ast.Expr) else None
            if not isinstance(call,ast.Call) or not isinstance(call.func,ast.Attribute):
                raise ValueError('ambiguous repair statement')
            if call.func.attr in aliases:
                call.func.attr = aliases[call.func.attr]
            if call.func.attr == 'sleep' and not call.args and not call.keywords:
                call.args = [ast.Constant(1)]
            for keyword in call.keywords:
                if keyword.arg == '_keys':
                    keyword.arg = 'modifiers'
            lines.append(ast.unparse(node))
    if not lines:
        # JSON aliases retain the same explicit point/keys, with no grounding inference.
        decoder = json.JSONDecoder(object_pairs_hook=unique_object)
        values = []
        for match in re.finditer(r'\{',text):
            try:
                value,_ = decoder.raw_decode(text[match.start():])
                if not isinstance(value,dict) or 'action_type' not in value:
                    continue
                kind = value['action_type']
                args = value.get('parameters',value.get('args'))
                if kind in {'click','double_click','right_click'} and isinstance(args,dict):
                    if set(args)-{'point','bbox'} or not isinstance(args.get('point'),list) or len(args['point'])!=2:
                        continue
                    args = dict(zip(('x','y'),args['point']))
                values.append(validate(dict(kind=kind,args=args),screenshot))
            except (ValueError,TypeError,KeyError):
                continue
        if len(values)!=1:
            raise ValueError('no unique explicit literal intent')
        return values[0]
    # Single-action recovery rejects sequences; the runtime uses parse_sequence.
    # Mixed terminal/control replies must never be silently reduced.
    return parse('\n'.join(lines),screenshot)


def original_intent(raw, screenshot):
    """Recover only representations whose literal action intent is unambiguous."""
    candidate = raw.strip()
    if candidate.startswith("```") and candidate.count("```") == 1 and "\n" in candidate:
        candidate = candidate.split("\n",1)[1]
        # The same parser recognizes both Python and JSON action contracts.
        return parse(candidate, screenshot)
    decoder = json.JSONDecoder(object_pairs_hook=unique_object)
    candidates = []
    for match in re.finditer(r"\{", raw):
        try:
            value, _ = decoder.raw_decode(raw[match.start():])
        except ValueError:
            continue
        if isinstance(value, dict) and set(value) == {"kind", "args"}:
            value = dict(value)
            if value["kind"] == "wait" and type(value["args"]) in (int, float):
                value["args"] = {"seconds": value["args"]}
            if value["kind"] == "hotkey" and isinstance(value["args"], list):
                value["args"] = {"keys": value["args"]}
            try:
                candidates.append(validate(value, screenshot))
            except ValueError:
                continue
    if len(candidates) != 1:
        raise ValueError("original reply does not identify exactly one recoverable literal action")
    return candidates[0]


@dataclass(frozen=True)
class RepairPolicy:
    attempts_per_error: int = 2
    calls_per_episode: int = 8

    def __post_init__(self):
        for value in (self.attempts_per_error, self.calls_per_episode):
            if type(value) is not int or value < 1:
                raise ValueError("repair limits must be positive integers")


class ProtocolRecovery:
    def __init__(self, policy, path, *, precheck_action_intent=False):
        self.policy, self.path = policy, Path(path)
        self.precheck_action_intent = precheck_action_intent
        self.calls = 0
        self.cases = 0

    def record(self, **value):
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(value, ensure_ascii=False) + "\n")
            stream.flush()
            os.fsync(stream.fileno())

    def repair_role(self, raw, error, role, state, validate, frame_id, source_request, request):
        """Repair JSON syntax only when a complete literal reply can be certified.

        Semantic/schema failures remain the original role's responsibility.
        Missing evidence, duplicate fields and ambiguous replies are never filled.
        """
        self.cases += 1
        case = self.cases
        try:
            text = raw.strip()
            if text.startswith("```") and text.count("```") == 1 and "\n" in text:
                text = text.split("\n", 1)[1].strip()
            try:
                literal = object_reply(text)
            except ValueError:
                start = text.find("{")
                if start < 0:
                    raise ValueError("no complete literal role object")
                literal, end = json.JSONDecoder(object_pairs_hook=unique_object).raw_decode(text[start:])
                if any(char in text[start+end:] for char in "{}[]"):
                    raise ValueError("ambiguous role objects")
                if not isinstance(literal, dict):
                    raise ValueError("role reply must be an object")
            expected = normalize_reply(role, literal, state)
            validate(expected)
        except (ValueError, TypeError, KeyError) as exc:
            self.record(event="unrepairable", kind="role", role=role, case=case,
                        source_request=source_request, original_reply=raw, parse_error=str(exc))
            return None
        for attempt in range(1, self.policy.attempts_per_error + 1):
            if self.calls >= self.policy.calls_per_episode:
                self.record(event="budget_exhausted", kind="role", role=role, case=case, source_request=source_request)
                return None
            self.calls += 1
            self.record(event="requested", kind="role", role=role, case=case, attempt=attempt,
                        source_request=source_request, frame=frame_id, original_reply=raw, parse_error=error)
            text = request({"original_reply": raw, "parse_error": error, "source_role": role,
                "instruction": "Return exactly the complete JSON object already present in original_reply. "
                               "Remove surrounding prose or an unclosed markdown fence only. Preserve every "
                               "key, value, boolean, list entry, evidence and verdict. Do not add missing fields. "
                               "If no unique complete object exists return {unrepairable:true}."})
            try:
                candidate = normalize_reply(role, object_reply(text), state)
                validate(candidate)
                # JSON equality must retain scalar types: True must not equal 1.
                if json.dumps(candidate, sort_keys=True) != json.dumps(expected, sort_keys=True):
                    raise ValueError("repair changed the original role content or verdict")
            except (ValueError, TypeError, KeyError) as exc:
                error = str(exc)
                self.record(event="rejected", kind="role", role=role, case=case, attempt=attempt,
                            repair_reply=text, parse_error=error)
                continue
            self.record(event="validated", kind="role", role=role, case=case, attempt=attempt,
                        repair_reply=text, value=candidate)
            return candidate
        return None

    def repair(self, raw, error, frame_id, screenshot, source_request, request) -> Action | None:
        """Return exactly one intent-preserving action or None; never truncate a sequence."""
        self.cases += 1
        case = self.cases
        expected = None
        if self.precheck_action_intent:
            try:
                expected = recovery_intent(raw, screenshot)
            except ValueError as exc:
                self.record(event="unrepairable", kind="action", case=case, frame=frame_id,
                            source_request=source_request, original_reply=raw, parse_error=str(exc))
                return None
        for attempt in range(1, self.policy.attempts_per_error + 1):
            if self.calls >= self.policy.calls_per_episode:
                self.record(event="budget_exhausted", case=case, source_request=source_request)
                return None
            self.calls += 1
            # Keep the original intent available on every attempt, including after
            # a failed repair. No task goal, plan or grader is supplied here.
            state = {"original_reply": raw, "parse_error": error,
                     "required_fields": {kind: sorted(fields) for kind, fields in FIELDS.items()
                                         if self.precheck_action_intent or kind != "middle_click"},
                     "instruction": "Normalize only the explicitly proposed action. Preserve its kind, "
                     "coordinates, keys, text, amounts and completion claim. Remove explanatory prose. "
                     "Accept explicit GUI namespace aliases and bare GUI function names. _keys means modifiers. "
                     "action_type click with parameters.point means kind click with literal x,y. "
                     "Wrap scalar wait args as {seconds:value}, hotkey arrays as {keys:array}. "
                     "Do not create actions from a narrative lacking an explicit action and parameters. "
                     "For ambiguous intent return {unrepairable:true,reason:string}. "
                     "Return exactly one {kind:string,args:object} otherwise."}
            self.record(event="requested", case=case, attempt=attempt, source_request=source_request,
                        frame=frame_id, original_reply=raw, parse_error=error)
            # The runtime records the repair request and usage before any dispatch.
            # A transport failure propagates without retrying an unknown request.
            text = request(state)
            try:
                action = parse(text, screenshot, extended=self.precheck_action_intent)
                original = expected if expected is not None else recovery_intent(raw, screenshot)
                if action != original:
                    raise ValueError("repair changed the original action or its literal parameters")
            except ValueError as exc:
                self.record(event="rejected", case=case, attempt=attempt, frame=frame_id,
                            repair_reply=text, parse_error=str(exc))
                error = str(exc)
                continue
            self.record(event="validated", case=case, attempt=attempt, frame=frame_id,
                        repair_reply=text, action=asdict(action))
            return action
        return None


ActionRecovery = ProtocolRecovery  # Existing SDK import remains supported.


def export(runs, destination):
    """Collect original/repaired pairs without modifying method code or results."""
    files = sorted(Path(runs).rglob("repairs.jsonl"))
    destination = Path(destination)
    if any(path.resolve() == destination.resolve() for path in files):
        raise ValueError("export destination cannot be a source log")
    with destination.open("x", encoding="utf-8") as output:
        for path in files:
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    value = json.loads(line)
                    output.write(json.dumps({"source": str(path), **value}, ensure_ascii=False) + "\n")


def main():
    parser = argparse.ArgumentParser(description="Export SAGE action repair evidence for local development")
    parser.add_argument("--runs", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    export(args.runs, args.out)


if __name__ == "__main__":
    main()
