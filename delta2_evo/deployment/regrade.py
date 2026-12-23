"""Regrade an immutable public patch. Optional diagnostics never produce an official score."""
import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

from ..datasets.grading import grade
from ..datasets.host import gym_score, SWE_SHA, image_id, digest, FORK


# Strict git-generated headers only. Preserve modifications, renames, config files,
# quoted paths, non-test paths and any ambiguous section byte for byte.
NEW_TEST = re.compile(
    rb"diff --git a/(?P<path>tests/(?:[\w-]+/)*(?:test_[\w-]+|[\w-]+_test)\.py) b/(?P=path)\n"
    rb"new file mode 100644\nindex 0+\.\.[a-f0-9]+\n--- /dev/null\n\+\+\+ b/(?P=path)\n@@ -0,0 "
)


def select_patch(patch, expected, diagnostic):
    if diagnostic and not expected:
        raise ValueError("diagnostic requires --expect-sha256")
    if expected and hashlib.sha256(patch).hexdigest() != expected:
        raise ValueError("frozen patch hash mismatch")
    if not diagnostic:
        return patch, []
    kept, excluded = [], []
    for section in re.split(rb"(?m)(?=^diff --git )", patch):
        match = NEW_TEST.match(section)
        if match:
            excluded.append(match["path"].decode("ascii"))
        else:
            kept.append(section)
    filtered = b"".join(kept)
    if not excluded or not filtered.startswith(b"diff --git "):
        raise ValueError("diagnostic needs both an added test and a retained patch")
    return filtered, excluded


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("attempt", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--expect-sha256")
    parser.add_argument("--diagnostic-source-only", action="store_true")
    parser.add_argument("--disable-snail", action="store_true")
    args = parser.parse_args()
    diagnostic = args.diagnostic_source_only
    if args.disable_snail and not diagnostic:
        parser.error("--disable-snail requires --diagnostic-source-only")
    os.umask(0o077)
    work = args.attempt.resolve()
    target = args.output.resolve()
    study = work.parents[2]
    if diagnostic and target.is_relative_to(study):
        raise ValueError("keep diagnostics outside the study")
    job = json.loads((work/'job.json').read_bytes())
    if job["benchmark"] != "swegym" or work.parent.name != job["id"]:
        raise ValueError("invalid SWE-Gym attempt")
    task = job['task'].split(':')[1]
    frozen = (work/'scratch/model.patch').read_bytes()
    patch, excluded = select_patch(frozen, args.expect_sha256, diagnostic)

    import docker
    import pyarrow.parquet as pq
    from swebench.harness import run_evaluation as grading
    from .launch import install_prebuilt, META
    checkout = Path(grading.__file__).resolve().parents[2]
    rev = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=checkout, text=True).strip()
    if rev != FORK or subprocess.check_output(["git", "diff", "HEAD", "--", "swebench"], cwd=checkout):
        raise ValueError("unregistered SWE-Gym evaluator")
    parquet = META['gym_parquet']
    if hashlib.sha256(parquet.read_bytes()).hexdigest() != SWE_SHA:
        raise ValueError("SWE-Gym training data mismatch")
    row, = pq.read_table(parquet, filters=[('instance_id', '=', task)],
                         columns=["instance_id", "repo", "base_commit", "problem_statement",
                                  "version", "test_patch", "hints_text", "PASS_TO_PASS", "FAIL_TO_PASS"]
                         ).to_pylist()
    spec = grading.make_test_spec(row)
    if spec.instance_id != task.lower() or not spec.FAIL_TO_PASS:
        raise ValueError("invalid evaluation specification")
    image = image_id(spec.instance_image_key)
    original = study/'results'/job['id']/'run.json'
    if original.exists():
        if json.loads(original.read_bytes())['environment'] != digest([task, image, SWE_SHA, FORK]):
            raise ValueError("grader environment changed")
    elif diagnostic:
        review = work/'audit/review-execution.jsonl'
        if {json.loads(line)['image'] for line in review.read_bytes().splitlines()} != {image}:
            raise ValueError("diagnostic image differs from the frozen review")
    target.mkdir(exist_ok=False)
    data = dict(task=task, job=job['id'], patch_sha256=hashlib.sha256(frozen).hexdigest())
    if diagnostic:
        data.update(diagnostic=True, official=False, training_eligible=False, image=image,
                    disable_snail=args.disable_snail, excluded=excluded,
                    diagnostic_patch_sha256=hashlib.sha256(patch).hexdigest())
        (target/'diagnostic.json').write_text(json.dumps(data))
    pred = dict(instance_id=spec.instance_id, model_name_or_path='delta2-diagnostic' if diagnostic else 'delta2-evo',
                model_patch=patch.decode())
    install_prebuilt()
    client = docker.from_env()
    try:
        result = grade(grading, spec, pred, client, target, diagnostic=diagnostic, disable_snail=args.disable_snail)
    finally:
        client.close()
    verdict = gym_score(task, result[1])
    if diagnostic:
        data['diagnostic_resolved'] = bool(verdict)
        (target/'diagnostic.json').write_text(json.dumps(data))
    else:
        (target/'report.json').write_text(json.dumps(result[1]))
        data['score'] = verdict
        (target/'regrade.json').write_text(json.dumps(data))
    print(data)


if __name__ == '__main__':
    main()
