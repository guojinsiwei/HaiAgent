"""Run python -B -m unittest test_limit75. No network, containers or credentials."""
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock, patch

import limit75


class Limit(Exception):
    pass


def respond(job, audit, offline, state, q):
    state["decisions"] += int(q["role"] in limit75.ROLES)
    state["roles"].append(q["role"])
    if q.get("fail"):
        raise RuntimeError("provider failure")
    return {"calls": ["last tool"]}


class TestLimit75(unittest.TestCase):
    def setUp(self):
        self.module = SimpleNamespace(
            __file__=__file__, SOLVER=set(limit75.ROLES), Limit=Limit,
            _plan={"id": "trial", "turns": 75}, _respond=respond)
        self.normal = Mock(return_value=None)
        self.host = SimpleNamespace(__file__=__file__, end_reason=self.normal)
        modules = patch.dict(sys.modules, fork_gate=self.module, host=self.host)
        modules.start()
        self.addCleanup(modules.stop)
        limit75.install()
        self.state = dict(decisions=74, roles=[])

    def request(self, role, **kw):
        return self.module._respond(dict(experiment="trial"), None, False,
                                    self.state, dict(role=role, **kw))

    def test_boundaries_and_last_tool(self):
        aux = ("critic", "semantic_planner", "monitor", "advisor", "compaction")
        for role in aux:
            self.request(role)
        self.assertEqual(self.state["decisions"], 74)
        self.assertEqual(self.request("solver")["calls"], ["last tool"])
        for role in (*aux, *limit75.ROLES):
            with self.assertRaisesRegex(Limit, "solver_turns"):
                self.request(role)
        self.assertEqual(self.state["decisions"], 75)
        self.assertEqual(self.state["roles"], [*aux, "solver"])

    def test_two_callers_compete_for_final_turn(self):
        barrier = threading.Barrier(2)

        def run(role):
            barrier.wait(timeout=3)
            try:
                self.request(role)
                return "admitted"
            except Limit as e:
                return str(e)

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(run, ["agent", "solver"]),
                                  ["admitted", "solver_turns"])
        self.assertEqual(len(self.state["roles"]), 1)

    def test_failed_final_turn(self):
        with self.assertRaisesRegex(RuntimeError, "provider failure"):
            self.request("solver", fail=True)
        with self.assertRaisesRegex(RuntimeError, "unsettled"):
            self.request("compaction")

    def test_scope_and_idempotence(self):
        bounded = self.module._respond
        limit75.install()
        self.assertIs(self.module._respond, bounded)
        self.module._plan["turns"] = 200
        with self.assertRaisesRegex(RuntimeError, "wrong experiment"):
            self.request("solver")
        self.host.__file__ = str(limit75.HERE.parent / "host.py")
        with self.assertRaisesRegex(RuntimeError, "different experiment"):
            limit75.install()

    def test_grading(self):
        meter = dict(solver=75, logical=86, physical=89, limit="solver_turns",
                     failed=False, offline=False)

        def reason(tools=92, **kw):
            return self.host.end_reason(dict(meter, **kw), 1, 400, [], tools, False)

        self.assertEqual(reason(), "solver_turns")
        for patch_ in (dict(solver=74), dict(solver=76), dict(logical=74),
                       dict(physical=85), dict(physical=401), dict(tools=601),
                       dict(failed=True), dict(error="unknown fee"), dict(offline=True)):
            with self.subTest(changes=patch_), self.assertRaises(RuntimeError):
                reason(**patch_)
        self.normal.assert_not_called()
        for limit in (None, "wall", "tools", "physical_requests"):
            reason(limit=limit)
        self.assertEqual(self.normal.call_count, 4)


if __name__ == "__main__":
    unittest.main()
