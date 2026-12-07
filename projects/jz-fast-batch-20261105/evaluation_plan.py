"""Read-only evaluation planning and native coverage diagnostics.

This helper never calls a model, edits a fixture, or authorizes publication.  The
production BackgroundWorker remains responsible for paired native evaluation,
task-level checks, accounting, and the release gate.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _experiences(version, collaboration=False):
    # Source citations are registry provenance, never role input.  Legacy rows
    # without a kind follow the production task-experience retrieval path.
    rows = {}
    for row in version.get('experiences', []):
        if (row.get('kind') == 'collaboration') == collaboration:
            if row['id'] in rows:
                raise ValueError('duplicate experience identity')
            rows[row['id']] = {key: value for key, value in row.items() if key != 'sources'}
    return rows


def _changed_ids(before, after):
    return sorted(key for key in before.keys() | after.keys()
                  if _canonical(before.get(key)) != _canonical(after.get(key)))


def build_evaluation_plan(baseline, candidate):
    """Classify actual changes while retaining the native workflow boundary."""
    if candidate.get('parent') not in (None, baseline['id']):
        raise ValueError('candidate parent differs from baseline')
    before, after = baseline.get('workflow'), candidate.get('workflow')
    hooks = {(value or {}).get('hook') for value in (before, after)}
    if 'agent_main' in hooks and hooks != {'agent_main'}:
        raise ValueError('native main evaluation requires both main workflow versions')
    graph_changed = _canonical(before) != _canonical(after)
    policy_changed = _canonical(baseline.get('execution_policy')) != _canonical(candidate.get('execution_policy'))
    task_ids = _changed_ids(_experiences(baseline), _experiences(candidate))
    collaboration_ids = _changed_ids(_experiences(baseline, True), _experiences(candidate, True))
    scope = ('main_workflow' if 'agent_main' in hooks else 'workflow' if before or after
             else 'execution_policy' if baseline.get('execution_policy') or candidate.get('execution_policy')
             else 'collaboration')
    changed = graph_changed or policy_changed or bool(task_ids)
    return {
        'schema_version': 1,
        'producer': 'jz_evaluation_plan',
        'baseline_id': baseline['id'], 'candidate_id': candidate['id'],
        'intervention_scope': scope,
        'workflow_changed': graph_changed,
        'execution_policy_changed': policy_changed,
        'changed_task_experience_ids': task_ids,
        'changed_collaboration_experience_ids': collaboration_ids,
        'runtime_changed': changed,
        'status': 'native_coverage_required' if changed else 'no_runtime_change',
        'requires_paid_workflow_operation_difference': graph_changed,
        'requires_task_experience_exposure': bool(task_ids) and not graph_changed and not policy_changed,
        'quality_status': 'unmeasured',
        'note': ('Retain the full pinned workflow in both arms. Collaboration lessons are '
                 'workflow-learning input; changing them alone does not change runtime retrieval.'),
    }


def _read_artifact(root, descriptor):
    if not isinstance(descriptor, dict) or set(descriptor) != {'path', 'sha256'}:
        raise ValueError('invalid artifact descriptor')
    path = (root / descriptor['path']).resolve()
    if not path.is_relative_to(root) or path == root:
        raise ValueError('artifact outside coverage directory')
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != descriptor['sha256']:
        raise ValueError('coverage artifact hash mismatch')
    return json.loads(data)


def inspect_native_coverage(plan, coverage_path):
    """Explain native coverage; never substitutes for validateMainCoverage.

    The optional retrieval_exposures are production controller events recorded
    by main_preflight. Missing events mean unknown exposure, never a zero-hit
    measurement. A mere version ID change or the inherited graph's presence is
    insufficient evidence that a task experience reached a model request.
    """
    coverage_path = Path(coverage_path).resolve()
    root = coverage_path.parent
    report = json.loads(coverage_path.read_bytes())
    if (report.get('producer') != 'native_frozen_controller_coverage'
            or report.get('paid_calls') != 0
            or report.get('baseline_id') != plan['baseline_id']
            or report.get('candidate_id') != plan['candidate_id']):
        raise ValueError('coverage belongs to a different candidate or producer')
    changed_ids = set(plan['changed_task_experience_ids'])
    cases = []
    for row in report.get('cases', []):
        item = {'case_id': row['case_id'], 'kind': row['kind'],
                'native_status': row.get('status'), 'changed_experience_hits': [],
                'exposure_recorded': True, 'native_input_changed': False}
        for arm in ('baseline', 'candidate'):
            descriptor = row.get(arm, {}).get('preflight', {}).get('main-preflight.json')
            if descriptor is None:
                item['exposure_recorded'] = False
                continue
            prefix = _read_artifact(root, descriptor)
            result = prefix.get('result', {})
            if (result.get('producer') != 'native_main_input_preflight'
                    or result.get('task_id') != row.get('task_id')
                    or result.get('runtime_sha256') != report.get('runtime_sha256')
                    or result.get('model_calls') != 0 or result.get('gui_actions') != 0):
                raise ValueError('native preflight identity or bounds mismatch')
            if arm == 'candidate':
                item['native_input_changed'] = result.get('stopped_on_input_change') is True
            exposures = prefix.get('retrieval_exposures')
            if exposures is None:
                item['exposure_recorded'] = False
                continue
            if not isinstance(exposures, list):
                raise ValueError('invalid native retrieval exposure records')
            for event in exposures:
                if (event.get('type') != 'collaboration_exposure'
                        or not isinstance(event.get('experience_ids'), list)):
                    raise ValueError('invalid native retrieval exposure event')
                if event.get('delivered') is True:
                    for identity in sorted(changed_ids.intersection(event['experience_ids'])):
                        item['changed_experience_hits'].append({
                            'arm': arm, 'experience_id': identity, 'role': event.get('role'),
                            'frame_id': event.get('frame_id'),
                        })
        cases.append(item)
    hits = [row for row in cases if row['changed_experience_hits'] and row['native_input_changed']]
    unknown = any(not row['exposure_recorded'] for row in cases) or not cases
    exposure = 'observed' if hits else 'unknown' if unknown else 'not_observed'
    if not plan['runtime_changed']:
        status = 'no_runtime_change'
    elif report.get('covered') is not True:
        status = 'blocked_native_coverage'
    elif plan['requires_task_experience_exposure'] and exposure != 'observed':
        status = 'blocked_exposure_unknown' if exposure == 'unknown' else 'blocked_no_task_experience_hit'
    else:
        status = 'ready_for_native_paired_evaluation'
    return {'schema_version': 1, 'producer': 'jz_coverage_diagnostic',
            'baseline_id': plan['baseline_id'], 'candidate_id': plan['candidate_id'],
            'status': status, 'native_reason_code': report.get('reason_code'),
            'task_experience_exposure': exposure, 'cases': cases,
            'requires_paid_workflow_operation_difference': plan['requires_paid_workflow_operation_difference'],
            'quality_status': 'unmeasured',
            'publication_authorized': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', required=True, help='Pinned baseline version JSON')
    parser.add_argument('--candidate', required=True, help='Pinned candidate version JSON')
    parser.add_argument('--coverage', help='Optional native coverage.json')
    args = parser.parse_args()
    plan = build_evaluation_plan(json.loads(Path(args.baseline).read_bytes()),
                                 json.loads(Path(args.candidate).read_bytes()))
    value = {'plan': plan}
    if args.coverage:
        value['coverage'] = inspect_native_coverage(plan, args.coverage)
    print(json.dumps(value, ensure_ascii=False, indent=2))
