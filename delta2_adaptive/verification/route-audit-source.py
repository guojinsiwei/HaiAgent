"""Recover route definitions from accepted, previously observed planner output."""
import json
import re


class RouteDefinitions:
    def __init__(self):
        self.routes = {}
        self.pending = None
        self.omitted = None

    def get(self, route_id):
        return self.routes.get(route_id)

    def inspect_event(self, entry):
        kind = entry["event"]
        if kind in ("semantic_planner_started", "semantic_planner_unavailable"):
            self.pending = None
        if kind == "role_response" and entry["role"] == "semantic_planner":
            self.pending = None
            value = entry.get("output")
            if isinstance(value, str):
                try:
                    value = json.loads(re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", value.strip().lstrip("\ufeff\u200b").lstrip()))
                except ValueError:
                    return
            if isinstance(value, dict):
                self.pending = value.get("new_routes", value.get("routes"))
        if kind in ("semantic_route_selected", "semantic_route_switched"):
            ids = entry.get("proposed_ids", [])
            candidates = self.pending
            self.pending = None
            self.omitted = None
            if not isinstance(candidates, list) or not ids or entry.get("source") != "planner":
                return
            if len(ids) == 1 and len(candidates) == 2:
                # Native V3 reports an omitted duplicate in a later event of the same transaction.
                self.omitted = (ids[0], candidates[0])
            elif len(ids) == len(candidates):
                for route_id, candidate in zip(ids, candidates):
                    self._register(route_id, candidate)
        if kind == "semantic_secondary_proposal_omitted" and self.omitted:
            if entry.get("index") == 2 and entry.get("reason") == "lower_ranked_duplicate":
                self._register(*self.omitted)
            self.omitted = None

    def _register(self, route_id, candidate):
        fields = ("progress_signal", "abandon_when", "target")
        if isinstance(candidate, dict) and all(isinstance(candidate.get(k), str) and candidate[k].strip() for k in fields):
            assert route_id not in self.routes
            self.routes[route_id] = {k: candidate[k] for k in fields}
