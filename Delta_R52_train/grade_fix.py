"""Work around Hydra's broken pytest-snail teardown only in its grading container."""
import hashlib
import json
from pathlib import Path
import re

from delta2_evo.datasets import grading as harness

TASK = "facebookresearch__hydra-1265"
IMAGE = "sha256:daae47a6c3a8dc36b56b3215448e116366d1cbb88804887191c1391065136753"
# Frozen eval.sh from the failed official attempt. The pytest invocation,
# selected test files, gold test patch and verdict computation stay fixed.
SCRIPT = "52d179400e8d7ae1242f6123e9b6566276e84ad1f50118bcb6c34d5d66a120f8"
OPTS = "-p no:snail -p no:pytest_snail -p no:pytest-snail"
_upstream = harness.grade


class _HydraClient(harness.GraderClient):
    def create(self, **kwargs):
        if self.created or self.client.images.get(kwargs["image"]).id != IMAGE:
            raise RuntimeError("unexpected Hydra grading container or image")
        env = dict(kwargs.get("environment") or {})
        env["PYTEST_ADDOPTS"] = (env.get("PYTEST_ADDOPTS", "") + " " + OPTS).strip()
        return super().create(**dict(kwargs, environment=env))


def _verify(spec, folder):
    if hashlib.sha256((folder / "eval.sh").read_bytes()).hexdigest() != SCRIPT:
        raise RuntimeError("Hydra evaluation script changed")
    text = (folder / "test_output.txt").read_text(errors="replace")
    if re.search(r"(?m)^plugins:.*\bsnail-[0-9]|pytest_snail/plugin\.py", text):
        raise RuntimeError("Hydra pytest-snail still present")
    # SWE-Gym uses the first whitespace-delimited token in a pytest node id.
    # Seven parameterized Hydra ids contain spaces. Check the actual terminal
    # status lines and collection count independently of the verdict.
    required = set(spec.FAIL_TO_PASS) | set(spec.PASS_TO_PASS)
    ids = re.findall(r"(?m)^(?:PASSED|FAILED|ERROR) (tests/\S+\.py::\S+)", text)
    counts = re.findall(r"(?m)^collected (\d+) items\s*$", text)
    if (len(required) != 259 or not required.issubset(ids) or len(ids) < 263
            or counts != [str(len(ids))]):
        raise RuntimeError("Hydra test execution incomplete")
    return len(ids)


def grade(grading, spec, pred, client, root, **kwargs):
    if spec.instance_id != TASK or kwargs.get("diagnostic") or kwargs.get("disable_snail"):
        return _upstream(grading, spec, pred, client, root, **kwargs)
    path = Path(root) / "grader.json"
    if path.exists():
        raise ValueError("fresh Hydra grading directory required")
    scoped = _HydraClient(client)
    repair = dict(issue="pytest_snail_teardown", image=IMAGE, eval_sha256=SCRIPT,
                  pytest_addopts=OPTS, coverage_verified=False)
    try:
        report = _upstream(grading, spec, pred, scoped, root, **kwargs)
        meta = json.loads(path.read_bytes())
        if not scoped.created or scoped.created != meta["container"] or not meta["verified"] or meta["diagnostic"]:
            raise RuntimeError("unverified Hydra grading container")
        folder = Path(grading.RUN_EVALUATION_LOG_DIR) / meta["run"] / pred["model_name_or_path"] / TASK
        repair["executed"] = _verify(spec, folder)
        repair["coverage_verified"] = True
        return report
    finally:
        if path.is_file():
            meta = json.loads(path.read_bytes())
            if meta["verified"] and not repair["coverage_verified"]:
                meta.update(verified=False, issues=["hydra_execution_unverified"])
            meta.update(disable_snail=True, repair=repair)
            path.write_text(json.dumps(meta))


def install():
    if harness.grade not in (_upstream, grade):
        raise RuntimeError("unexpected grading wrapper")
    harness.grade = grade
