"""Offline preparation: separate development payloads from a committed test vault.

This utility copies task contents without printing them. It does not certify
historical non-exposure, contact a model, create a VM, or start an experiment.
"""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path

from hld_gui import Gate, Study
from hld_gui.schema import canonical
from train_osworld import digest, source_digest, validate_plan, write


def read(path):
    return json.loads(Path(path).read_bytes())


def prepare(campaign_path, reservation_path, history_path, workspace, output):
    legacy, reservation, history = map(read, (campaign_path, reservation_path, history_path))
    workspace, output = Path(workspace).resolve(), Path(output).resolve()
    source = (workspace / reservation["content_source"]).resolve()
    if not source.is_relative_to(workspace):
        raise ValueError("Task source must stay within the declared workspace")
    payload = source.read_bytes()
    if hashlib.sha256(payload).hexdigest() != reservation["content_sha256"]:
        raise ValueError("Task source differs from the metadata audit")
    # No task text is logged or supplied to an optimizer during preparation.
    all_rows = {row["id"]: row for row in json.loads(payload)["tasks"]}
    test_ids = reservation["task_ids"]
    if len(test_ids) != len(set(test_ids)) or not test_ids:
        raise ValueError("Holdout reservation must be nonempty and unique")
    expected = {row["id"]: row for row in reservation["metadata"]}
    for task_id in test_ids:
        row = all_rows[task_id]
        if (row["sha256"] != expected[task_id]["sha256"]
                or row["group"] != reservation["groups"][task_id]
                or row["task"]["id"] != task_id):
            raise ValueError("Holdout payload identity differs from audit metadata")
    def minimal(row):
        return {key: row[key] for key in ("id", "group", "task")}
    vault = [minimal(all_rows[t]) for t in test_ids]
    splits = dict(search_train=legacy["search_train"], search_selection=legacy["search_selection"],
                  development=legacy["manifest"]["development"],
                  confirmation=legacy["manifest"]["confirmation"], test=test_ids)
    visible = [t for split, ids in splits.items() if split != "test" for t in ids]
    old_rows = {row["id"]: row for row in legacy["manifest"]["tasks"]}
    training = [minimal(old_rows[t]) for t in visible]
    groups = {row["id"]: row["group"] for row in training + vault}
    # These host-method choices must be explicit in each new study's hash.
    # Preserve deliberate ablations; never migrate an existing frozen study.
    config = dict(task_memory_enabled=True, memory_capacity=32, memory_recall=4,
                  role_protocol_retries=1, role_output_mode="json_object")
    config.update(legacy["config"])
    settings = {key: legacy[key] for key in ("max_search_evaluations", "max_proposals", "minibatch_size", "seed")}
    if "require_full_coverage" in legacy:
        settings["require_full_coverage"] = legacy["require_full_coverage"]
    settings.update(gate=asdict(Gate(**legacy["gate"])), config_sha256=digest(config),
                    source_sha256=source_digest(), training_manifest_sha256=digest(training),
                    test_manifest_sha256=digest(vault))
    evidence = {"reservation_sha256": hashlib.sha256(Path(reservation_path).read_bytes()).hexdigest(),
                "history_sha256": hashlib.sha256(Path(history_path).read_bytes()).hexdigest(),
                "limitations": reservation.get("limitations", [])}
    protocol = dict(dataset="OSWorldVerified:369:" + reservation["pool_sha256"], splits=splits,
        groups=groups, settings=settings, analysis=dict(primary="paired_success_rate",
            invalid="report_unresolved_no_retry", bootstrap_seed=legacy["seed"], bootstrap_samples=2000),
        test_status=reservation["status"], audit_evidence=canonical(evidence))
    contacts = {key: history[key] for key in ("exposed_ids", "exposed_groups")}
    contacts["source_evidence"] = [canonical(item) if not isinstance(item, str) else item
                                  for item in history["source_evidence"]]
    # Validate before creating any output; create() repeats validation under its
    # exclusive new-directory contract. An existing study is never overwritten.
    Study.validate(protocol, history=contacts)
    output.mkdir(parents=True, exist_ok=False)
    (output / "USER-STOP").write_text("Prepared offline; experiment remains user-stopped.\n", encoding="utf-8")
    study = Study.create(output / "study", protocol, history=contacts)
    learning_dir, evaluator_dir = output / "learning", output / "evaluator-only"
    learning_dir.mkdir()
    evaluator_dir.mkdir(mode=0o700)
    plan = dict(study_root=str(study.root), study_id=study.identity, manifest=training, config=config)
    validate_plan(plan, study)
    write(learning_dir / "campaign.json", plan)
    with (evaluator_dir / "tasks.json").open("x", encoding="utf-8") as stream:
        stream.write(canonical(vault))
    (evaluator_dir / "tasks.json").chmod(0o600)
    summary = dict(study_id=study.identity, status="prepared_stopped", test_status=reservation["status"],
        split_counts={key: len(ids) for key, ids in splits.items()},
        learning_contains_test_payload=False, training_pool=len(splits["search_train"])+len(splits["search_selection"]),
        maximum_reflection_task_coverage=min(len(splits["search_train"]),
            settings["max_proposals"] * settings["minibatch_size"]),
        history_evidence=evidence, source_sha256=settings["source_sha256"],
        final_test_admitted=reservation["status"] != "unverified",
        note="Filesystem owner remains trusted; deploy evaluator-only files outside the learner account/mount.")
    write(output / "PREPARED.json", summary)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("campaign", "reservation", "history", "workspace", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    summary = prepare(args.campaign, args.reservation, args.history, args.workspace, args.output)
    print(json.dumps({key: summary[key] for key in ("status", "test_status", "split_counts", "final_test_admitted")}))
