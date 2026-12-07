#!/usr/bin/env python3
"""Run the audited standalone core tests; never import the entire test tree.

Only the standard library is used by this runner. Network connections, GUI
imports and subprocess launches are rejected while selected tests execute.
Broader YZ/provider/controller suites are inventoried, not claimed as passed.
"""
from __future__ import annotations

import argparse
import ast
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import sys
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]
AUDITED_MODULES = frozenset({
    "test_additive_actions", "test_additive_agent", "test_additive_graph",
    "test_additive_learning", "test_additive_parallel", "test_additive_resume",
    "test_cua_lite", "test_fragments", "test_protocol_adaptation",
    "test_protocol_repair_contract", "test_protocol_replay", "test_solver_seed",
    "test_zh_graph", "test_zh_learning", "test_zh_revision",
})
# These suites directly or transitively import the real Linux billing runtime.
# A Windows no-op flock substitute would not validate accounting and is not used.
LINUX_RUNTIME_MODULES = frozenset({
    "test_collaboration_learning", "test_experience_proposal_size",
    "test_collaboration_lifecycle", "test_evaluation_runner",
    "test_execution_policy_evaluation", "test_learning_phase",
    "test_main_paid_proof", "test_main_workflow_host", "test_online_ablation",
    "test_provider_rate_quota", "test_workflow_evaluation", "test_workflow_host",
    "test_main_workflow_learning", "test_policy_learning", "test_workflow_learning",
    "test_workflow_proposal",
})
NODE_CONTROLLER_MODULES = frozenset({
    "test_collaboration_learning", "test_collaboration_lifecycle",
    "test_evaluation_runner", "test_execution_policy_evaluation",
    "test_experience_proposal_size", "test_learning_phase", "test_main_paid_proof",
    "test_main_workflow_learning", "test_online_ablation", "test_policy_learning",
    "test_workflow_evaluation", "test_workflow_host", "test_workflow_learning",
    "test_workflow_proposal",
})
FIXTURE_TEST = "test_protocol_adaptation.AdaptationTests.test_real_failed_outputs"


def inventory(root: Path) -> list[dict]:
    """Read ASTs without importing unsupported tests or triggering their setup."""
    rows = []
    fcntl_available = importlib.util.find_spec("fcntl") is not None
    for path in sorted((root / "tests").glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
        declared = [
            path.stem + "." + node.name + "." + method.name
            for node in tree.body if isinstance(node, ast.ClassDef)
            for method in node.body
            if isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef))
            and method.name.startswith("test_")
        ]
        selected = (path.stem in AUDITED_MODULES
                    or path.name.startswith("test_prompt_efficiency"))
        status = "selected" if selected else "not_selected"
        reason = ("audited standalone core with synthetic model/environment fixtures"
                  if selected else "outside the audited standalone core; not imported or executed")
        if not selected and path.stem in LINUX_RUNTIME_MODULES and not fcntl_available:
            status = "unsupported"
            reason = "real Linux fcntl locking is unavailable; no fake locking module is installed"
        if not selected and path.stem in NODE_CONTROLLER_MODULES:
            missing = [name for name in ("cli.mjs", "yz_source/src/rpc.mjs")
                       if not (root / name).is_file()]
            reason += "; Node/controller integration is outside the standalone additive core"
            if missing:
                status = "unsupported"
                reason += "; bundled integration entry points missing: " + ", ".join(missing)
        if path.stem == "test_provider_rate_quota":
            reason += "; provider/transport tests are outside this runner's scope"
        rows.append({"module": path.stem, "file": path.relative_to(root).as_posix(),
                     "status": status, "reason": reason,
                     "declared_test_methods": declared})
    present = {row["module"] for row in rows}
    # Missing audited files are loader errors, never silently reduced coverage.
    for module in sorted(AUDITED_MODULES - present):
        rows.append({"module": module, "file": "tests/" + module + ".py",
                     "status": "selected", "reason": "required audited test module is missing",
                     "declared_test_methods": []})
    return rows


def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


class MissingFixture(unittest.TestCase):
    def __init__(self, identifier, reason):
        super().__init__()
        self.identifier, self.reason = identifier, reason

    def id(self):
        return self.identifier

    def shortDescription(self):
        return self.identifier

    def runTest(self):
        self.skipTest(self.reason)


def build_suite(root: Path, rows: list[dict]) -> unittest.TestSuite:
    sys.path[:0] = [str(root), str(root / "tests"), str(root / "yz_source")]
    loader = unittest.TestLoader()
    modules = [row["module"] for row in rows if row["status"] == "selected"]
    suite = loader.loadTestsFromNames(modules)
    fixture = root.parent / "jz-additive-six-arm-20261107" / "protocol-failure-fixtures.json"
    cases = []
    for case in flatten(suite):
        if case.id() == FIXTURE_TEST and not fixture.is_file():
            case = MissingFixture(case.id(), "external production fixture is missing: " + str(fixture))
        cases.append(case)
    if not cases:
        raise RuntimeError("no audited standalone test cases were found")
    return unittest.TestSuite(cases)


def install_offline_guard():
    """Fail a test that attempts real I/O; do not replace any billing locks."""
    blocked_events = {
        "socket.connect", "socket.getaddrinfo", "socket.bind", "socket.sendto", "socket.sendmsg",
        "subprocess.Popen", "os.system", "os.posix_spawn", "os.fork", "os.exec",
        "os.spawn", "os.startfile", "os.startfile/2",
    }
    gui_roots = {"pyautogui", "pywinauto", "desktop_env", "playwright", "selenium", "cua"}

    def audit(event, args):
        if event in blocked_events:
            raise RuntimeError("offline test runner blocked real I/O: " + event)
        if event == "import" and args[0].split(".", 1)[0] in gui_roots:
            raise RuntimeError("offline test runner blocked a live GUI import: " + args[0])

    sys.addaudithook(audit)


class JsonResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.records = []

    def record(self, test, status, reason=None):
        row = {"id": test.id(), "status": status}
        if reason is not None:
            row["reason"] = reason
        self.records.append(row)

    def addSuccess(self, test):
        super().addSuccess(test)
        self.record(test, "passed")

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.record(test, "failed", self._exc_info_to_string(err, test))

    def addError(self, test, err):
        super().addError(test, err)
        self.record(test, "error", self._exc_info_to_string(err, test))

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.record(test, "skipped", reason)

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self.record(test, "expected_failure", self._exc_info_to_string(err, test))

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self.record(test, "unexpected_success", "test marked expectedFailure unexpectedly passed")

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            status = "failed" if issubclass(err[0], test.failureException) else "error"
            self.record(subtest, status, self._exc_info_to_string(err, test))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, default=ROOT / "validation" / "offline-tests.json",
                        help="JSON output path (default: ZHv1/validation/offline-tests.json)")
    parser.add_argument("--verbose", action="store_true", help="show each selected test")
    args = parser.parse_args(argv)
    report_path = args.report.resolve()
    started = time.monotonic()
    rows, result, runner_error = [], None, None
    sys.dont_write_bytecode = True
    try:
        rows = inventory(ROOT)
        install_offline_guard()
        suite = build_suite(ROOT, rows)
        result = unittest.TextTestRunner(verbosity=2 if args.verbose else 1,
                                         resultclass=JsonResult).run(suite)
    except Exception as error:
        runner_error = type(error).__name__ + ": " + str(error)
    counts = {
        "passed": sum(row["status"] == "passed" for row in result.records) if result else 0,
        "failed": len(result.failures) if result else 0,
        "failures": len(result.failures) if result else 0,
        "errors": len(result.errors) if result else 0,
        "skipped": len(result.skipped) if result else 0,
        "expected_failures": len(result.expectedFailures) if result else 0,
        "unexpected_successes": len(result.unexpectedSuccesses) if result else 0,
        "tests_run": result.testsRun if result else 0,
    }
    success = result is not None and result.wasSuccessful() and runner_error is None
    status = ("passed_with_skips" if counts["skipped"] else "passed") if success else "failed"
    report = {
        "schema_version": 1, "status": status,
        "generated_at": datetime.now(timezone.utc).isoformat(), "root": str(ROOT),
        "python": {"executable": sys.executable, "version": sys.version, "platform": sys.platform},
        "scope": {"not_full_suite": True, "description": "audited standalone additive core and prompt efficiency tests",
                  "network_calls_allowed": False, "subprocesses_allowed": False,
                  "live_gui_allowed": False, "fake_fcntl_installed": False},
        "environment": {"fcntl_available": importlib.util.find_spec("fcntl") is not None,
                        "controller_rpc_present": (ROOT / "yz_source/src/rpc.mjs").is_file(),
                        "root_cli_present": (ROOT / "cli.mjs").is_file()},
        "inventory": rows, "counts": counts, "tests": result.records if result else [],
        "coverage": {
            "description": "selected standalone test suites; not measured line coverage",
            "core_modules": sorted(AUDITED_MODULES),
            "prompt_efficiency_modules": [row["module"] for row in rows
                                          if row["status"] == "selected"
                                          and row["module"].startswith("test_prompt_efficiency")],
            "selected_modules": [row["module"] for row in rows if row["status"] == "selected"],
            "counts_scope": "counts include only selected tests; unsupported/unselected modules are listed in inventory",
            "external_fixture": str(ROOT.parent / "jz-additive-six-arm-20261107"
                                    / "protocol-failure-fixtures.json"),
            "excluded_behaviors": ["live models/providers", "real GUI/environment dispatch",
                                   "network/server I/O", "Node/controller integration"],
        },
        "duration_seconds": round(time.monotonic() - started, 6), "runner_error": runner_error,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    unsupported = sum(row["status"] == "unsupported" for row in rows)
    unselected = sum(row["status"] == "not_selected" for row in rows)
    print(json.dumps({"status": status, "counts": counts, "unsupported_modules": unsupported,
                      "not_selected_modules": unselected, "report": str(report_path),
                      "runner_error": runner_error}, ensure_ascii=True))
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
