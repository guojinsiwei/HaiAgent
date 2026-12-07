"""Reuse only complete, known-cost training evidence under the same graph.

Historical runtime provenance stays explicit. Validation and test always execute
under the repaired runtime; failed training attempts get a new independent run.
"""
import hashlib
import json
from pathlib import Path
import shutil


def reuse(root, job, policy_id, validate, save):
    manifest = Path(root)/'resume-training.json'
    if job['split'] != 'train' or not manifest.exists():
        return False
    row = json.loads(manifest.read_text()).get(job['task']['id'])
    if not row or row['policy_id'] != policy_id:
        return False
    source = Path(row['source'])
    for filename, digest in row['sha256'].items():
        if hashlib.sha256((source/filename).read_bytes()).hexdigest() != digest:
            raise ValueError('Historical training evidence changed')
    destination = Path(root)/job['out']
    if destination.exists():
        return False
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, destination)
    save(destination/'import-provenance.json', dict(row, interpretation=
        'Historical training experience only; runtime differs. No validation or test reuse.'))
    validate(job['out'], job['arm'])
    return True
