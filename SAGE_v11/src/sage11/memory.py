"""Bounded recollection of observations within one GUI episode."""
from collections import Counter, OrderedDict
from dataclasses import dataclass
from hashlib import sha256
import json
import re
import unicodedata


CONTEXT_BYTES = {"planner": 4096, "solver": 3072, "monitor": 2048, "critic": 3072}
ENTRY_LIMITS = {"checkpoint": 48, "probe": 32, "failure": 16, "observation": 8, "action": 4}
MAX_FRAMES = 8
MAX_FRAME_BYTES = 4 * 1024 * 1024
MAX_ARCHIVE_BYTES = 12 * 1024 * 1024
_PNG = b"\x89PNG\r\n\x1a\n"
_HASH = re.compile(r"[0-9a-f]{64}")
_WORDS = re.compile(r"[^\W_]+", re.UNICODE)
_HAN = re.compile(r"[\u3400-\u9fff]+")
_STOP = frozenset("and are at by click for from in into is it of on or select the to with".split())
_ROLE_PRIORITY = {
    "planner": {"probe": 4, "failure": 3, "checkpoint": 2, "observation": 1, "action": 1},
    "solver": {"probe": 4, "checkpoint": 3, "failure": 2, "observation": 1, "action": 1},
    "monitor": {"checkpoint": 4, "probe": 3, "observation": 2, "failure": 1, "action": 2},
    "critic": {"checkpoint": 4, "probe": 3, "observation": 2, "failure": 1, "action": 2},
}
_SHORTCUTS = {("s", False): "Save", ("s", True): "Save As", ("z", False): "Undo",
              ("z", True): "Redo", ("y", False): "Redo"}
_GUI_ACTIONS = frozenset(("click", "double_click", "triple_click", "right_click", "middle_click", "move", "drag", "drag_to",
                          "scroll", "type", "press", "hotkey"))


def _text(value, limit):
    return value.strip()[:limit] if isinstance(value, str) else ""


def _key(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _terms(text):
    text = _key(text)
    terms = set(_WORDS.findall(text)) - _STOP
    for run in _HAN.findall(text):
        terms.update(run[i:i + 2] for i in range(len(run) - 1))
    return terms


def _size(value):
    # ASCII JSON bounds the actual UTF-8 wire size under either ensure_ascii setting.
    return len(json.dumps(value, ensure_ascii=True))


def _excerpt(text, byte_limit):
    if _size(text) <= byte_limit:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if _size(text[:mid] + "...") <= byte_limit:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo] + "..."


@dataclass(frozen=True)
class _Fact:
    step: int
    frame_id: str
    status: str
    observation: str
    next_check: str


@dataclass
class _Record:
    kind: str
    label: str
    route: str
    fact: _Fact
    first: _Fact
    last_seen: int
    previous: _Fact | None = None
    route_ref: str = ""


class TaskMemory:
    def __init__(self):
        self._entries = {kind: OrderedDict() for kind in ENTRY_LIMITS}
        self._frames = {}
        self._last_gui = None
        self.latest_monitor_source = None
        self._latest_probe = None

    @staticmethod
    def _source(step, frame_id):
        if type(step) is not int or not 0 <= step < 2**63:
            raise ValueError("step must be a non-negative action index")
        if not isinstance(frame_id, str) or not _HASH.fullmatch(frame_id):
            raise ValueError("frame_id must be a SHA-256 digest")

    def _put(self, kind, label, route, fact):
        entries = self._entries[kind]
        # Search tolerates spelling/case variants. Identity must still distinguish
        # case-sensitive identifiers and paths such as Report.ods and report.ods.
        key = (label, "" if kind == "action" else route)
        record = entries.get(key)
        if record is None:
            record = _Record(kind, label, route, fact, fact, fact.step)
            if kind == "probe":
                identity = json.dumps([fact.frame_id, fact.step, label, route], ensure_ascii=True)
                record.route_ref = "p-" + sha256(identity.encode()).hexdigest()[:16]
            entries[key] = record
        else:
            if fact.step < record.last_seen:
                return
            record.last_seen = fact.step
            old = record.fact
            if old.status != fact.status:
                record.previous = old
                record.first = fact
            if kind in {"action", "failure"} or (old.status, old.observation, old.next_check) != (fact.status, fact.observation, fact.next_check):
                record.fact = fact
                record.route = route
            entries.move_to_end(key)
        if len(entries) > ENTRY_LIMITS[kind]:
            entries.popitem(last=False)

    def bind_probe(self, probe, monitor_state):
        """Resolve an explicit continuation using only probes shown in this request."""
        if "continues" not in probe:
            return probe
        ref = probe["continues"]
        shown = monitor_state.get("episode_memory", {}).get("records", ())
        if not any(row.get("kind") == "probe" and row.get("route_ref") == ref for row in shown):
            return None
        matches = [r for r in self._entries["probe"].values() if r.route_ref == ref]
        if len(matches) != 1:
            return None
        owner = matches[0]
        # Exact names for another stored route contradict this reference. This
        # also protects case-sensitive paths when two visible labels look alike.
        named = self._entries["probe"].get((probe["question"].strip(), probe["route"].strip()))
        if named is not None and named is not owner:
            return None
        siblings = [r for r in self._entries["probe"].values() if r is not owner]
        for field, value in (("label", probe["question"].strip()), ("route", probe["route"].strip())):
            if value != getattr(owner, field) and any(value == getattr(r, field) for r in siblings):
                return None
        return {**{k: v for k, v in probe.items() if k != "continues"},
                "question": owner.label, "route": owner.route}

    def record_monitor(self, step, frame_id, result, png=None):
        self._source(step, frame_id)
        self._check_png(frame_id, png)
        # Raw role messages are validated by the episode. Read bounded subsets even
        # when called directly by an offline replay.
        if not isinstance(result, dict):
            raise ValueError("monitor result must be an object")
        self.latest_monitor_source = (step, frame_id)
        self._latest_probe = None
        observation = _text(result.get("evidence"), 600)
        if observation:
            self._put("observation", observation, "", _Fact(step, frame_id, "observed", observation, ""))
        points = result.get("checkpoints", ())
        if isinstance(points, (list, tuple)):
            for point in points[:32]:
                if not isinstance(point, dict):
                    continue
                label = _text(point.get("item"), 600)
                status = point.get("status")
                note = _text(point.get("evidence"), 600)
                if label and note and status in ("pending", "done", "blocked"):
                    self._put("checkpoint", label, "", _Fact(step, frame_id, status, note, ""))
        probe = result.get("probe")
        if isinstance(probe, dict):
            question = _text(probe.get("question"), 600)
            route = _text(probe.get("route"), 600)
            status = probe.get("outcome")
            note = _text(probe.get("observation"), 600)
            if question and route and note and status in ("open", "supported", "ruled_out"):
                fact = _Fact(step, frame_id, status, note, _text(probe.get("next_check"), 400))
                self._put("probe", question, route, fact)
                self._latest_probe = (question, route)
        self._retain_frames(frame_id, png)

    def record_failure(self, step, frame_id, reason, route, png=None):
        self._source(step, frame_id)
        self._check_png(frame_id, png)
        route, reason = _text(route, 600), _text(reason, 600)
        if route and reason:
            self._put("failure", "Failed route", route, _Fact(step, frame_id, "failed", reason, ""))
        self._retain_frames(frame_id, png)

    def record_effect(self, step, frame_id, action, png=None):
        """Call only after an acknowledged GUI action and its subsequent observation."""
        self._source(step, frame_id)
        kind = action.get("kind") if isinstance(action, dict) else None
        if not isinstance(kind, str) or kind not in _GUI_ACTIONS:
            return
        args = action.get("args")
        if not isinstance(args, dict):
            return
        # Store only the operation class for other GUI actions; typed text,
        # filenames, clipboard contents and arbitrary keys never enter this store.
        keys = args.get("keys") if kind == "hotkey" else None
        if kind == "press" and isinstance(args.get("modifiers"), list):
            keys = [*args["modifiers"], args.get("key")]
        if (not isinstance(keys, list) or len(keys) not in (2, 3)
                or not all(isinstance(key, str) and len(key) <= 12 for key in keys)):
            if self._last_gui is None or step >= self._last_gui[0]:
                self._last_gui = (step, kind)
            return
        keys = [key.casefold() for key in keys]
        modifiers = set(keys[:-1])
        shortcut = _SHORTCUTS.get((keys[-1], "shift" in modifiers))
        if (len(modifiers) != len(keys) - 1 or modifiers - {"ctrl", "command", "shift"}
                or len(modifiers & {"ctrl", "command"}) != 1):
            shortcut = None
        if shortcut:
            self._check_png(frame_id, png)
            fact = _Fact(step, frame_id, "dispatched", "Shortcut sent. Inspect the resulting state.", "")
            self._put("action", shortcut, "+".join(keys), fact)
            self._retain_frames(frame_id, png)
        if self._last_gui is None or step >= self._last_gui[0]:
            self._last_gui = (step, kind)

    def _records(self):
        for entries in self._entries.values():
            yield from entries.values()

    @staticmethod
    def _check_png(frame_id, png):
        if png is not None and not isinstance(png, bytes):
            raise ValueError("archived screenshot must be bytes")
        if png is not None and len(png) <= MAX_FRAME_BYTES:
            if not png.startswith(_PNG) or sha256(png).hexdigest() != frame_id:
                raise ValueError("archived screenshot does not match its frame ID")

    def _retain_frames(self, frame_id, png):
        if png is not None and len(png) <= MAX_FRAME_BYTES:
            self._frames[frame_id] = png
        priorities = {}
        for row in self._records():
            priority = {"observation": 0, "checkpoint": 2, "probe": 3, "failure": 3, "action": 3}[row.kind]
            # Keep the first actual evidence for a finding across paraphrases.
            for fact, weight in ((row.fact, priority), (row.first, priority + 1),
                                 (row.previous, priority + 2)):
                if fact and fact.frame_id in self._frames:
                    key = (weight, fact.step)
                    priorities[fact.frame_id] = max(priorities.get(fact.frame_id, key), key)
        kept, used = {}, 0
        for digest in sorted(priorities, key=priorities.get, reverse=True):
            data = self._frames[digest]
            if used + len(data) <= MAX_ARCHIVE_BYTES:
                kept[digest] = data
                used += len(data)
                if len(kept) == MAX_FRAMES:
                    break
        self._frames = kept

    def archive(self):
        return self._frames.copy()

    def _render(self, row, frame_id):
        def summary(fact, limit):
            return {"step": fact.step, "frame_id": fact.frame_id, "frame_available": fact.frame_id in self._frames,
                    "status": fact.status, "observation": _excerpt(fact.observation, limit)}
        record = {"kind": row.kind, "label": _excerpt(row.label, 160), **summary(row.fact, 300)}
        record["same_frame"] = row.fact.frame_id == frame_id
        if row.route:
            record["route"] = _excerpt(row.route, 200)
        if row.fact.next_check:
            record["next_check"] = _excerpt(row.fact.next_check, 200)
        if row.previous is not None:
            record["previous"] = summary(row.previous, 120)
        if row.first.frame_id != row.fact.frame_id:
            record["first_source"] = {"step": row.first.step, "frame_id": row.first.frame_id,
                                      "frame_available": row.first.frame_id in self._frames}
        return record

    def observed_actions(self, *, step=2**63 - 1):
        """Recent receipts per shortcut category, in chronological order."""
        result = []
        for row in sorted(self._entries["action"].values(), key=lambda r: r.fact.step):
            if row.fact.step > step:
                continue
            latest = row.fact
            action = {"kind": "action", "label": row.label, "status": "dispatched", "shortcut": row.route,
                      "step": latest.step, "frame_id": latest.frame_id, "frame_available": latest.frame_id in self._frames}
            if row.first.step < latest.step:
                action["first_step"] = row.first.step
            if self._last_gui and latest.step < self._last_gui[0] <= step:
                action["later_gui_step"], action["later_gui_kind"] = self._last_gui
            result.append(action)
        return result

    def context(self, role, query, *, step, frame_id, current_report=False, reported_points=()):
        self._source(step, frame_id)
        if role not in CONTEXT_BYTES:
            raise ValueError("unsupported memory role")
        terms = _terms(_text(query, 3000))
        rows = [r for r in self._records() if r.fact.step <= step and (role != "critic" or r.kind != "action")]
        documents = [_terms(" ".join((r.label, r.route, r.fact.observation, r.fact.next_check)))
                     for r in rows]
        counts = Counter(term for document in documents for term in terms & document)

        decision = role in {"planner", "solver"}

        def current(row):
            return row.last_seen == step

        def rank(index):
            row = rows[index]
            # A rare object, filename or route should survive intervening GUI navigation.
            relevance = sum(1 / counts[t] for t in sorted(terms & documents[index]))
            priority = _ROLE_PRIORITY[role][row.kind]
            if role == "critic":
                priority += 2 * (row.fact.frame_id in self._frames) + int(row.previous is not None)
            elif row.kind == "probe" and row.fact.status == "open" and (not current_report or current(row)):
                priority += 2
            return relevance, priority, row.last_seen, row.fact.step

        result = {"scope": "episode_history", "records": []}
        ranked = sorted(range(len(rows)), key=rank, reverse=True)
        if role == "monitor":
            # One live hypothesis should survive a page full of ordinary checkpoints.
            open_index = next((i for i in ranked if rows[i].kind == "probe" and rows[i].fact.status == "open"), None)
            if open_index is not None:
                ranked.remove(open_index)
                ranked.insert(0, open_index)
        grouped = set()
        if decision and current_report and self.latest_monitor_source == (step, frame_id):
            # Current unresolved items share the very same observation. Keep a
            # single provenance header and avoid repeating it for every fact.
            points = {p["item"]: p for p in reported_points if p["status"] in {"pending", "blocked"}}
            if points:
                group = {"step": step, "frame_id": frame_id, "pending": {}, "blocked": {}, "omitted": len(points)}
                for label, point in points.items():
                    bucket = group[point["status"]]
                    bucket[label] = _excerpt(point["evidence"], 360)
                    group["omitted"] -= 1
                    if _size(group) > 1450:
                        del bucket[label]
                        group["omitted"] += 1
                    else:
                        grouped.add(label)
                result["current_evidence"] = group
        if decision and ranked:
            # Reserve a place after the best query match for an outstanding lead.
            # Unrelated observations from a busy screen cannot fill the whole prompt.
            outstanding = next((i for i in ranked if rows[i].kind == "probe" and rows[i].fact.status == "open"
                                and (not current_report or current(rows[i]))), None)
            if outstanding is not None and outstanding != ranked[0]:
                ranked.remove(outstanding)
                ranked.insert(1, outstanding)
            # The latest rejection is the starting point for route recovery. Keep
            # one negative result alongside the selected lead even on a busy page.
            recent_failure = max((i for i in ranked if rows[i].kind == "failure"),
                                 key=lambda i: (rows[i].last_seen, i), default=None)
            if recent_failure is not None and recent_failure not in ranked[:2]:
                ranked.remove(recent_failure)
                ranked.insert(2, recent_failure)
            if current_report:
                # Bring the latest explicit probe and one currently blocked/pending
                # item forward. Retain past matches, including rejected routes.
                first = []
                for kind, statuses in (("probe", ("open", "supported", "ruled_out")),
                                       ("checkpoint", ("pending", "blocked"))):
                    index = next((i for i in ranked if rows[i].kind == kind and current(rows[i])
                                  and rows[i].fact.status in statuses), None)
                    if index is not None:
                        first.append(index)
                if recent_failure is not None:
                    first.append(recent_failure)
                ranked = first + [i for i in ranked if i not in first]
        # These decision-makers receive a fresh screenshot on every call and
        # cannot request archive images. Use the detailed provenance view for
        # Critic and keep a bounded working set alongside a current report.
        byte_limit = min(CONTEXT_BYTES[role], 1536 + _size(result.get("current_evidence", {}))) if current_report else CONTEXT_BYTES[role]
        included_observation = False
        for i in ranked:
            row = rows[i]
            if row.kind == "checkpoint" and row.label in grouped:
                continue
            if current_report and row.kind == "observation" and (current(row) or included_observation):
                continue
            record = self._render(row, frame_id)
            if role == "monitor" and row.kind == "probe":
                record["route_ref"] = row.route_ref
            if (decision and row.kind == "probe" and "next_check" in record and
                    (self.latest_monitor_source != (step, frame_id) or self._latest_probe != (row.label, row.route))):
                record["prior_next_check"] = record.pop("next_check")
            if current_report and row.kind == "observation":
                record["label"] = "Monitor"
            if current_report:
                record.pop("frame_available")
                record.pop("same_frame")
                # Previous images and explanations remain in memory for Critic.
                # For choosing the next action, the last change of status and
                # when it happened are sufficient alongside the latest source.
                record.pop("first_source", None)
                if "previous" in record:
                    record["previous"] = {k:record["previous"][k] for k in ("step", "status")}
                record["observation"] = _excerpt(record["observation"], 220)
            result["records"].append(record)
            if _size(result) > byte_limit:
                result["records"].pop()
            elif row.kind == "observation":
                included_observation = True
            if current_report and len(result["records"]) == (3 if grouped else 4):
                break
        return result
