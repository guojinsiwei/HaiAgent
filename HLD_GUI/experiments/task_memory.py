"""Bounded, episode-local experience with explicit evidence and use feedback.

The host supplies observed frame metadata and acknowledged GUI transitions.
Monitor statements are attributed observations, never official scores or causal
proof. No persistence, retrieval service, model calls or cross-task import exists.
"""
from copy import deepcopy
import hashlib
import json
import re


OUTCOMES = frozenset({"progress", "no_progress", "contradicted", "unknown"})
DECISIONS = frozenset({"apply", "recheck", "different_route", "not_applicable", "justified_retry"})
ACTION_REASON_LIMIT = 8192


def _json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


def _text(value, name, limit=512):
    if type(value) is not str or not value.strip() or len(value) > limit:
        raise ValueError("Invalid memory " + name)
    return value.strip()


def _ids(value):
    if type(value) is not list or any(type(x) is not str for x in value) or len(set(value)) != len(value):
        raise ValueError("Expected unique memory/evidence IDs")
    return value


def _words(value):
    return set(re.findall(r"[\w]+", value.casefold()))


class TaskMemory:
    def __init__(self, task_id, enabled=True, max_items=32, recall_limit=4, sink=None):
        self.task_id = _text(task_id, "task_id", 200)
        if type(enabled) is not bool or type(max_items) is not int or not 1 <= max_items <= 128:
            raise ValueError("Invalid memory capacity")
        if type(recall_limit) is not int or not 1 <= recall_limit <= max_items:
            raise ValueError("Invalid memory retrieval limit")
        if sink is not None and not callable(sink):
            raise ValueError("Memory sink must be callable")
        self.enabled, self.max_items, self.recall_limit, self.sink = enabled, max_items, recall_limit, sink
        self._frames, self._transitions, self._items = {}, {}, {}
        self._revision, self._action_revision = -1, -1
        self._next_transition = self._next_memory = self._next_route = 1
        self._route, self._exposure = None, None

    def _emit(self, event, **values):
        if self.enabled and self.sink:
            self.sink(deepcopy(dict(event=event, task_id=self.task_id, **values)))

    def _current(self, revision):
        if type(revision) is not int or revision != self._revision:
            raise ValueError("Memory request needs the current observed revision")

    def observe(self, revision, data):
        if type(revision) is not int or revision < 0 or revision < self._revision or not isinstance(data, dict):
            raise ValueError("Invalid observation revision")
        if data.get("task_id", self.task_id) != self.task_id:
            raise ValueError("Cross-task memory observation")
        digest = data.get("screenshot_sha256")
        if type(digest) is not str or not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
            raise ValueError("Observation needs its actual screenshot SHA256")
        frame = dict(id=f"F{revision}", revision=revision, screenshot_sha256=digest.lower())
        if revision == self._revision:
            if frame != self._frames[frame["id"]]:
                raise ValueError("An observation revision cannot change")
            return deepcopy(frame)
        self._frames[frame["id"]] = frame
        self._revision, self._exposure = revision, None
        # Memory records retain source frame IDs/hashes; old screenshots belong to
        # the host archive and are never presented as currently visible evidence.
        while len(self._frames) > 2 * self.max_items + 8:
            self._frames.pop(next(iter(self._frames)))
        return deepcopy(frame)

    def record_transition(self, before_revision, after_revision, action, reason, bindings=None):
        self._current(after_revision)
        before, after = f"F{before_revision}", f"F{after_revision}"
        if (type(before_revision) is not int or before_revision >= after_revision or before not in self._frames
                or after_revision <= self._action_revision or not isinstance(action, dict) or not action):
            raise ValueError("Transition requires distinct observed before/after frames and one new action")
        _json(action)
        reason = _text(reason, "action reason", ACTION_REASON_LIMIT)
        expected = self._route["memory_use"] if self._route else []
        if bindings is not None and bindings != expected:
            raise ValueError("Action memory bindings must come from the current reviewed route")
        # Long typed content has a marked preview; the action digest and host's
        # immutable GUI log retain identity without bloating every later prompt.
        summary, truncated = deepcopy(action), []
        for key, value in summary.items():
            if isinstance(value, str) and len(value) > 240:
                summary[key], truncated = value[:240], truncated + [key]
        transition = dict(id=f"T{self._next_transition}", task_id=self.task_id,
            before=before, after=after, before_revision=before_revision, after_revision=after_revision,
            before_sha256=self._frames[before]["screenshot_sha256"], after_sha256=self._frames[after]["screenshot_sha256"],
            action=summary, action_sha256=hashlib.sha256(_json(action).encode()).hexdigest(),
            truncated_action_fields=truncated, reason=reason,
            route_id=self._route["id"] if self._route else None, memory_use=deepcopy(expected))
        self._next_transition += 1
        self._action_revision = after_revision
        self._exposure = None
        if self.enabled:
            self._transitions[transition["id"]] = transition
            for use in expected:
                self._items[use["id"]]["uses"] += 1
            while len(self._transitions) > 8:
                expired = self._transitions.pop(next(iter(self._transitions)))
                self._emit("transition_expired", transition_id=expired["id"], assessed=False)
            self._emit("memory_action_bound", transition=transition)
        return deepcopy(transition)

    def _retry_frames(self, item, frames):
        return [fid for fid in frames if self._frames[fid]["revision"] > item["after_revision"]
                and self._frames[fid]["screenshot_sha256"] != item["after_sha256"]]

    def context(self, query, revision, *, prefer_active=False, visible_frame_ids=None):
        self._current(revision)
        if type(query) is not str or type(prefer_active) is not bool:
            raise ValueError("Memory query must be text and route preference boolean")
        if not self.enabled:
            return dict(enabled=False, records=[], pending_transitions=[], visible_frames=[], route=None)
        pending = [x for x in self._transitions.values() if x["after_revision"] == revision]
        frames = list(dict.fromkeys([f for x in pending for f in (x["before"], x["after"])] + [f"F{revision}"]))
        if visible_frame_ids is not None:
            supplied = _ids(visible_frame_ids)
            if not supplied or not set(supplied) <= set(frames):
                raise ValueError("Visible memory frames must match current displayed observations")
            frames = list(supplied)
            pending = [x for x in pending if {x["before"], x["after"]} <= set(frames)]
        pinned = {x["id"] for x in self._route["memory_use"]} if self._route else set()
        route_revision = self._route["revision"] if self._route else -1
        query_terms = _words(query)
        def rank(item):
            overlap = len(query_terms & _words(" ".join(item[k] for k in ("condition", "lesson", "next_probe"))))
            # Planning must see feedback newer than its route even when all recall
            # slots were bound. Execution explicitly keeps its reviewed records.
            fresh = not prefer_active and (item["updated_revision"] > route_revision
                                          or item["updated_revision"] == revision)
            return (fresh, item["id"] in pinned, overlap, item["updated_revision"])
        records = deepcopy(sorted(self._items.values(), key=rank, reverse=True)[:self.recall_limit])
        for item in records:
            # Eligibility is host-derived and ephemeral. The model need not infer
            # revision ordering or compare hashes, and cannot amend stored evidence.
            eligible = self._retry_frames(item, frames)
            item["retry_eligible_frames"] = eligible
            item["allowed_decisions"] = sorted(DECISIONS if eligible else DECISIONS - {"justified_retry"})
        self._exposure = dict(revision=revision, ids=[x["id"] for x in records], transitions=[x["id"] for x in pending], frames=frames)
        return deepcopy(dict(enabled=True, records=records, pending_transitions=pending, visible_frames=frames, route=self._route))

    def review(self, reviews, visible_ids, revision, *, commit=True):
        self._current(revision)
        visible_ids = _ids(visible_ids)
        if type(reviews) is not list or type(commit) is not bool:
            raise ValueError("Invalid memory reviews")
        exposure = self._exposure or dict(ids=[], frames=[])
        if set(visible_ids) != set(exposure["ids"]) or any(x not in self._items for x in visible_ids):
            raise ValueError("Memory review must use exactly the retrieved IDs")
        seen, bindings = set(), []
        for review in reviews:
            if not isinstance(review, dict) or set(review) != {"id", "decision", "reason", "new_evidence"}:
                raise ValueError("Invalid memory review fields")
            mid, decision = review["id"], review["decision"]
            if type(mid) is not str or mid not in visible_ids or mid in seen or type(decision) is not str or decision not in DECISIONS:
                raise ValueError("Unknown, repeated or invalid memory decision")
            seen.add(mid)
            reason = _text(review["reason"], "review reason")
            evidence = _ids(review["new_evidence"])
            if any(fid not in exposure["frames"] for fid in evidence):
                raise ValueError("Memory review cites an undisplayed frame")
            eligible = self._retry_frames(self._items[mid], exposure["frames"])
            if decision == "justified_retry" and not set(evidence) & set(eligible):
                raise ValueError(
                    "Retry needs newer changed visual evidence for " + mid
                    + "; retry_eligible_frames=" + _json(eligible)
                    + ". The outcome frame " + self._items[mid]["after"]
                    + " cannot be newer evidence for itself. Choose different_route for a changed "
                    "action/route, recheck to inspect, or another allowed_decisions value; "
                    "do not invent evidence.")
            if decision != "not_applicable":
                bindings.append(dict(id=mid, decision=decision, reason=reason, new_evidence=deepcopy(evidence)))
        if seen != set(visible_ids):
            raise ValueError("Every retrieved experience needs an explicit applicability decision")
        route = dict(id=f"R{self._next_route}", revision=revision, memory_use=bindings)
        if commit and self.enabled:
            self._next_route += 1
            self._route = deepcopy(route)
            self._emit("memory_route_bound", route=route, reviews=reviews)
        return deepcopy(route)

    def admit(self, observations, *, visible_transition_ids, revision, commit=True):
        self._current(revision)
        visible_transition_ids = _ids(visible_transition_ids)
        if type(observations) is not list or type(commit) is not bool:
            raise ValueError("Invalid memory observations")
        exposure = self._exposure or dict(transitions=[], frames=[])
        if set(visible_transition_ids) != set(exposure["transitions"]):
            raise ValueError("Monitor must use the currently displayed transitions")
        planned, seen = [], set()
        items = deepcopy(self._items)
        next_id = self._next_memory
        for observation in observations:
            if not isinstance(observation, dict) or set(observation) != {"transition_id", "outcome", "condition", "lesson", "next_probe"}:
                raise ValueError("Invalid memory observation fields")
            tid, outcome = observation["transition_id"], observation["outcome"]
            if type(tid) is not str or tid not in visible_transition_ids or tid in seen or type(outcome) is not str or outcome not in OUTCOMES:
                raise ValueError("Unknown, repeated or invalid transition outcome")
            transition = self._transitions.get(tid)
            if (transition is None or transition["after_revision"] != revision
                    or not {transition["before"], transition["after"]} <= set(exposure["frames"])):
                raise ValueError("Transition outcome requires its actual visible before/after evidence")
            seen.add(tid)
            texts = {key: _text(observation[key], key) for key in ("condition", "lesson", "next_probe")}
            for use in transition["memory_use"]:
                counter = "unknowns" if outcome == "unknown" else "successes" if outcome == "progress" else "failures"
                items[use["id"]][counter] += 1
            similar = next((m for m in items.values() if all(m[k] == v for k, v in texts.items())
                            and m["outcome"] == outcome and m["action_sha256"] == transition["action_sha256"]), None)
            if similar:
                item = similar
            else:
                protected = {x["id"] for t in self._transitions.values() for x in t["memory_use"]}
                protected.update(x["id"] for x in (self._route or {}).get("memory_use", []))
                if len(items) >= self.max_items:
                    evictable = [x for x in items.values() if x["id"] not in protected]
                    if not evictable:
                        planned.append((tid, outcome, None))
                        continue
                    del items[min(evictable, key=lambda m: m["updated_revision"])["id"]]
                item = dict(id=f"M{next_id}", task_id=self.task_id, created_revision=revision, uses=0, successes=0, failures=0, unknowns=0)
                next_id += 1
            item.update(**texts, outcome=outcome, source="monitor", source_transition=tid,
                before=transition["before"], after=transition["after"], after_revision=revision,
                before_sha256=transition["before_sha256"], after_sha256=transition["after_sha256"],
                action=deepcopy(transition["action"]), action_sha256=transition["action_sha256"],
                truncated_action_fields=transition["truncated_action_fields"], updated_revision=revision)
            items[item["id"]] = item
            planned.append((tid, outcome, deepcopy(item)))
        if seen != set(visible_transition_ids):
            raise ValueError("Every displayed transition needs a result; use unknown when evidence is insufficient")
        if commit and self.enabled:
            self._items, self._next_memory = items, next_id
            for tid, outcome, item in planned:
                transition = self._transitions.pop(tid)
                self._emit("memory_action_reviewed", transition_id=tid, outcome=outcome,
                    memory_use=transition["memory_use"], source="monitor", causal_benefit_proven=False)
                self._emit("memory_admitted" if item else "memory_capacity", record=item, transition_id=tid)
            self._exposure = None
        return deepcopy([item for _, _, item in planned if item is not None])
