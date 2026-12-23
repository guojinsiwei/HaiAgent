"""Run the upstream evaluator and keep diagnostics separate from official grades."""
import json
import re
import secrets
from pathlib import Path
from .grade_audit import audit_verdict

MEMORY = "64g"


class GraderClient:
    def __init__(self, client, *, disable_snail=False):
        self.client = client
        self.containers = self
        self.created = None
        self.disable_snail = disable_snail

    def __getattr__(self, name):
        return getattr(self.client, name)

    def create(self, **kwargs):
        kwargs["mem_limit"] = MEMORY
        if self.disable_snail:
            env = dict(kwargs.get("environment") or {})
            env["PYTEST_ADDOPTS"] = (env.get("PYTEST_ADDOPTS", "") + " -p no:snail -p no:pytest_snail").strip()
            kwargs["environment"] = env
        container = self.client.containers.create(**kwargs)
        self.created = container.id
        return container


def output_issues(text):
    """Model-written tests may pass even when the evaluator's test patch failed."""
    if not text.strip():
        return ["missing_test_output"]
    issues = []
    if re.search(r"(?m)^error: .*: (?:already exists in working directory|patch does not apply|"
                 r"does not exist in index|already exists in index)\s*$", text):
        issues.append("test_patch_conflict")
    if ("pytest_snail/plugin.py" in text and "in pytest_unconfigure" in text and
            "AssertionError: plugin is not registered" in text):
        issues.append("pytest_snail_teardown")
    if re.search(
        r'(?im)(?:line \d+:\s*(?:\d+\s+)?(?:Killed|Segmentation fault|Aborted|Terminated)\b'
        r'|^\s*(?:Killed|Out of memory|Fatal Python error:|ERROR collecting |INTERNALERROR>)'
        r'|^.*Interrupted: \d+ errors? during collection|^.*Tests Timed Out)', text):
        issues.append("grader_interrupted")
    if not re.search(r'(?m)^(?:PASSED|FAILED|ERROR) \S+::|\b\d+ (?:passed|failed)\b', text):
        issues.append("no_test_results")
    return issues


def verify_output(text):
    issues = output_issues(text)
    if issues:
        raise RuntimeError("incomplete grader output: " + ", ".join(issues))


def grade(grading, spec, pred, client, root, *, diagnostic=False, disable_snail=False):
    if disable_snail and not diagnostic:
        raise ValueError("plugin changes are diagnostic only")
    token = "evo-" + secrets.token_hex(10)
    wrapper = GraderClient(client, disable_snail=disable_snail)
    meta = dict(run=token, task=spec.instance_id, memory=MEMORY, timeout=1800,
                diagnostic=diagnostic, disable_snail=disable_snail, verified=False)
    path = Path(root)/'grader.json'
    path.write_text(json.dumps(meta))
    output = Path(grading.RUN_EVALUATION_LOG_DIR)/token/pred['model_name_or_path']/spec.instance_id/'test_output.txt'
    try:
        result = grading.run_instance(spec, pred, rm_image=False, force_rebuild=False,
                                      client=wrapper, run_id=token, timeout=1800)
    except Exception as exc:
        path.write_text(json.dumps(dict(meta, container=wrapper.created, issues=["grader_exception"],
                                        error_type=type(exc).__name__)))
        raise
    text = output.read_text(errors='replace') if output.is_file() else ""
    issues = output_issues(text)
    if (not wrapper.created or not isinstance(result, (list, tuple)) or len(result) != 2
            or result[0] != spec.instance_id):
        issues.append("incomplete_official_grader")
    elif (not isinstance(result[1], dict) or set(result[1]) != {spec.instance_id}
          or not isinstance(result[1][spec.instance_id], dict)):
        issues.append("wrong_grading_report")
    else:
        row = result[1][spec.instance_id]
        if row.get("patch_successfully_applied") is not True:
            issues.append("official_patch_not_applied")
        if type(row.get("resolved")) is not bool:
            issues.append("missing_official_verdict")
        else:
            meta["reported_resolved"] = row["resolved"]
        issues.extend(audit_verdict(text, row))
        if issues:
            # Retain the official report for diagnosis even if grade() raises.
            # Never publish it in the verified results directory.
            (Path(root)/"unverified-report.json").write_text(json.dumps(result[1]), encoding="utf-8")
    path.write_text(json.dumps(dict(meta, container=wrapper.created, issues=issues, verified=not issues)))
    if issues:
        raise RuntimeError("invalid SWE-Gym grade: " + ", ".join(issues))
    return result
