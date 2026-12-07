"""Rebuild the historical v4/VLAA comparison from archived official receipts."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


PACKAGE = Path(__file__).resolve().parents[1]
ROOT = PACKAGE.parent
AUDIT = PACKAGE / "audit"
FILES = {
    "manifest": ROOT / "SAGE_v5/runs/matched93-20261125/matched-plan.json",
    "frozen": ROOT / "SAGE_v6/runs/audit-repair-20261126/evidence.json",
    "vlaa_archive": ROOT / "HLD_GUI/runs/frozen100-20261129/baseline-coverage-audit.json",
    "originals": AUDIT / "paired-source-receipts.json",
    "recovery": AUDIT / "recovery-source-receipts.json",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_rows(rows, field):
    result = {row[field]: row for row in rows}
    require(len(result) == len(rows), f"duplicate {field} in input")
    return result


def compare(rows, score_field):
    both = [row for row in rows if row[score_field] is not None and row["vlaa_score"] is not None]
    tally = Counter((row[score_field] == 1, row["vlaa_score"] == 1) for row in both)
    return {
        "common": len(both), "v4_full": tally[True, True] + tally[True, False],
        "vlaa_full": tally[True, True] + tally[False, True],
        "both_full": tally[True, True], "v4_only": tally[True, False],
        "vlaa_only": tally[False, True], "neither_full": tally[False, False],
    }


def rebuild():
    inputs, pins = {}, {}
    for name, path in FILES.items():
        data = path.read_bytes()
        inputs[name] = json.loads(data.decode("utf-8-sig"))
        pins[str(path.relative_to(ROOT).as_posix())] = sha256(data).hexdigest()
    plan = inputs["manifest"]
    ids = plan["test"]
    manifest = unique_rows(plan["tasks"], "id")
    source = unique_rows(inputs["originals"], "task_id")
    official = unique_rows(inputs["vlaa_archive"]["methods"]["vlaa_gui"], "task_id")
    graph = inputs["frozen"]["frozen"]["policies"]["v4"]
    recovery = inputs["recovery"]
    recovered = {r["grade"]["task_id"]: r for r in recovery["v4_recovery"]}
    mapping = recovery["recovery-20261126-effective-map.json"]
    require(len(set(ids)) == len(ids) and set(ids) == source.keys(), "frozen test coverage differs")
    require(len(recovered) == len(recovery["v4_recovery"]), "duplicate recovery")
    require({f"test/v4/{i}/attempt-001" for i in recovered} ==
            {p for p in mapping if p.startswith("test/v4/")}, "recovery receipt coverage differs")
    rows = []
    for task_id in ids:
        entry = source[task_id]
        item = manifest[task_id]
        canonical_hash = sha256(json.dumps(item["task"], sort_keys=True).encode()).hexdigest()
        original = entry["v4_grade"]
        require(original["task_id"] == item["task"]["id"] == task_id and
                original["task_sha256"] == canonical_hash, f"v4 task mismatch: {task_id}")
        grade = original
        v4_graph, settings = entry["v4_graph"], entry["v4_config"]
        grade_path, grade_hash = entry["v4_grade_path"], entry["v4_grade_sha256"]
        if task_id in recovered:
            update = recovered[task_id]
            grade = update["grade"]
            grade_path, grade_hash = update["path"], update["grade_sha256"]
            dest = mapping[f"test/v4/{task_id}/attempt-001"]
            require(original["score"] is None and grade_path.endswith("/" + dest + "/grade.json"),
                    f"invalid recovery selection: {task_id}")
            v4_graph, settings = update["graph"], update["settings"]
        require(grade["task_sha256"] == canonical_hash and grade["task_id"] == task_id and
                v4_graph == graph and grade["status"] == "graded" and grade["cleaned"] and
                grade["wz7_cleanup_verified"] and 0 <= grade["score"] <= 1, f"unverified v4 record: {task_id}")
        baseline_score = entry["vlaa_score"]
        binding_hash = None
        if entry["vlaa_status"] == "completed":
            base = official[task_id]
            binding = base["task_binding"]
            binding_hash = binding["task_sha256"]
            cfg = base["config"]
            require(entry["vlaa_result_id"] == task_id and entry["vlaa_error"] is None and
                    base["result_sha256"] == entry["vlaa_result_sha256"] and
                    base["config_sha256"] == entry["vlaa_config_sha256"] and
                    binding["sha256"] == entry["vlaa_binding_sha256"] and
                    binding_hash == item["sha256"] and base["cleanup"]["verified"] and
                    base["unknown_ledger_requests"] == 0 and baseline_score == base["official_score"] and
                    0 <= baseline_score <= 1, f"unverified VLAA record: {task_id}")
            require(settings["model"] == cfg["solver_model"] == cfg["role_model"] == "glm-5.3-flash" and
                    settings["reasoning_effort"] == cfg["reasoning_effort"] and
                    (settings["max_actions"], settings["max_calls"], settings["seconds"]) ==
                    (cfg["max_steps"], cfg["max_requests"], cfg["max_seconds"]), f"config mismatch: {task_id}")
        else:
            require(baseline_score is None and entry["vlaa_status"] == "engineering_failure",
                    f"unexpected VLAA outcome: {task_id}")
        rows.append(dict(task_id=task_id, manifest_sha256=item["sha256"], v4_canonical_sha256=canonical_hash,
                         v4_grade_path=grade_path, v4_grade_sha256=grade_hash,
                         v4_original_score=original["score"], v4_effective_score=grade["score"],
                         v4_score_source="mapped_recovery" if task_id in recovered else "original",
                         v4_project_tokens=grade["project_tokens"], v4_project_calls=grade["project_calls"],
                         v4_assistance_tokens=grade["assistance_tokens"], v4_assistance_calls=grade["assistance_calls"],
                         vlaa_bound_task_sha256=binding_hash, vlaa_score=baseline_score,
                         vlaa_tokens=official[task_id]["usage"]["total_tokens"] if baseline_score is not None else None,
                         vlaa_calls=official[task_id]["model_requests"] if baseline_score is not None else None,
                         vlaa_status=entry["vlaa_status"], vlaa_result_path=entry["vlaa_result_path"],
                         vlaa_result_sha256=entry["vlaa_result_sha256"]))
    total = recovery["recovery-20261126-test-summary.json"]["v4"]
    require(total["valid"] == len(rows) and total["success"] == sum(r["v4_effective_score"] == 1 for r in rows),
            "aggregate differs from official effective test summary")
    return dict(scope="Frozen 66 historical test tasks, all v4 officially mapped recoveries; "
                      "VLAA-GUI formal main attempts with official score, matching task, model, "
                      "resource limits, recorded cleanup and complete ledger.",
                limitations="Historical regression. The output-token settings, per-request timeouts and "
                            "monetary limits of the two systems differ. Missing official scores stay null. "
                            "Separate VLAA supplemental campaigns are outside the archived main attempts.",
                source_sha256=pins, v4_frozen_graph=graph, planned=len(rows),
                v4_all_successes=total["success"], first_attempts=compare(rows, "v4_original_score"),
                effective=compare(rows, "v4_effective_score"),
                selected_attempt_usage_common={
                    k: sum(r[k] for r in rows if r["vlaa_score"] is not None)
                    for k in ("v4_project_tokens", "v4_project_calls", "v4_assistance_tokens",
                              "v4_assistance_calls", "vlaa_tokens", "vlaa_calls")
                },
                excluded_task_ids=[r["task_id"] for r in rows if r["vlaa_score"] is None], rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="write the full per-task audit to this JSON file")
    options = parser.parse_args()
    report = rebuild()
    if options.output:
        options.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("planned", "v4_all_successes", "first_attempts", "effective")}, indent=2))
