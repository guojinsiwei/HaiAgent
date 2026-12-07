"""Choose one source-pinned candidate per learning boundary, preserving deferred work."""
from pathlib import Path
import copy
import json


def execution_workflow(graph):
    if not isinstance(graph, dict) or not isinstance(graph.get('nodes'), list):
        return graph
    return {**graph, 'nodes': sorted(graph['nodes'], key=lambda node: node['id'])}


def runtime_part(version):
    """Collaboration notes alone do not change the solving runtime."""
    return {
        'experiences': [row for row in version.get('experiences', []) if row.get('kind') == 'task'],
        'workflow': execution_workflow(version.get('workflow')),
        'execution_policy': version.get('execution_policy'),
    }


def lane_part(version, lane):
    kind = 'task' if lane == 'task' else 'collaboration'
    result = {'experiences': [row for row in version.get('experiences', []) if row.get('kind') == kind]}
    if lane == 'workflow':
        result.update(workflow=execution_workflow(version.get('workflow')),
                      execution_policy=version.get('execution_policy'))
    return result


def candidate_lane(candidate, parent):
    changed = [lane for lane in ('task', 'workflow') if lane_part(candidate, lane) != lane_part(parent, lane)]
    return changed[0] if len(changed) == 1 else 'mixed' if changed else None


def choose_evaluation_candidate(registry_state, current_id, learned_candidate,
                                updates_root, current_after_episode, lane=None):
    """Retry coverage only with the unchanged parent and a fresh batch workspace.

    Candidate selection uses order and prior attempt boundaries, never scores.
    A later caller can add new independent development coverage before evaluation;
    terminal quality failures or unresolved engineering/accounting outcomes stay
    archived. No registry state or historical summaries are modified here.
    """
    if lane not in (None, 'task', 'workflow'):
        raise ValueError('unknown evaluation lane')
    versions = registry_state['versions']
    if current_id not in versions:
        raise ValueError('evaluation parent missing from registry')
    if registry_state.get('active', current_id) != current_id:
        raise ValueError('stale evaluation parent')
    if type(current_after_episode) is not int or current_after_episode < 0:
        raise ValueError('invalid evaluation boundary')
    queue = {}

    def register(candidate_id, boundary):
        if not isinstance(candidate_id, str) or not candidate_id:
            return None
        return queue.setdefault(candidate_id, {'first_seen': boundary, 'last_attempt': None,
                                                'status': 'deferred'})

    paths = sorted((p for p in Path(updates_root).glob('*/summary.json')
                    if p.parent.name.isdecimal() and int(p.parent.name) < current_after_episode),
                   key=lambda p: int(p.parent.name))
    for path in paths:
        boundary = int(path.parent.name)
        summary = json.loads(path.read_bytes())
        if lane is not None and 'lanes' in (summary.get('learning') or {}):
            learned = summary['learning']['lanes'].get(lane, {})
            evaluation_row = (summary.get('evaluations') or {}).get(lane, {})
            summary = {'learning': learned, **evaluation_row}
        learned = summary.get('learning') or {}
        candidate = learned.get('candidate') or {}
        candidate_id = candidate.get('id')
        register(candidate_id, boundary)
        selection = summary.get('evaluation_selection') or summary
        for deferred_id in selection.get('deferred_candidate_ids', []):
            register(deferred_id, boundary)
        evaluation = summary.get('evaluation') or {}
        evaluated_id = (evaluation.get('origin_candidate_id') or selection.get('candidate_id')
                        or evaluation.get('candidate_id')
                        or candidate_id)
        row = register(evaluated_id, boundary)
        if row is not None and evaluation.get('status'):
            row['status'] = evaluation['status']
            row['last_attempt'] = boundary
            row['evaluated_candidate_id'] = evaluation.get('candidate_id', evaluated_id)

    new_id = (learned_candidate or {}).get('id')
    register(new_id, current_after_episode)
    # Completed reports are authoritative even if a summary write was interrupted.
    terminal_reports = {}
    for report in registry_state.get('reports', {}).values():
        candidate_id = (report.get('report') or {}).get('candidate_id')
        if report.get('eligible') is False:
            terminal_reports[candidate_id] = 'rejected'
    promoted = {row.get('to') for row in registry_state.get('history', [])
                if row.get('action') == 'promote'}
    eligible = []
    skipped = []
    for candidate_id, row in queue.items():
        candidate = versions.get(candidate_id)
        reason = None
        if candidate is None:
            reason = 'candidate_missing_from_registry'
        elif candidate.get('quarantined', False):
            reason = 'quarantined'
        elif candidate_id in promoted or candidate_id == current_id:
            reason = 'already_active_or_promoted'
        elif lane is not None and candidate_lane(candidate, versions.get(candidate.get('parent'), {})) != lane:
            reason = 'different_or_mixed_learning_lane'
        elif candidate.get('parent') != current_id:
            if lane is None:
                reason = 'stale_parent'
            elif lane_part(versions.get(candidate.get('parent'), {}), lane) != lane_part(versions[current_id], lane):
                reason = 'same_lane_changed_requires_new_learning'
        elif runtime_part(candidate) == runtime_part(versions[current_id]):
            reason = 'hypotheses_only_no_runtime_change'
        if reason is None and lane is not None and runtime_part(candidate) == runtime_part(versions[candidate['parent']]):
            reason = 'hypotheses_only_no_runtime_change'
        if reason is None and row.get('evaluated_candidate_id', candidate_id) in terminal_reports:
            reason = terminal_reports[row.get('evaluated_candidate_id', candidate_id)]
        if reason is None and row['status'] not in ('deferred', 'blocked_coverage'):
            reason = row['status']
        if reason:
            skipped.append({'candidate_id': candidate_id, 'reason': reason})
            continue
        eligible.append((candidate_id, row))
    eligible.sort(key=lambda pair: (
        pair[1]['last_attempt'] if pair[1]['last_attempt'] is not None else pair[1]['first_seen'],
        pair[1]['last_attempt'] is not None,
        pair[1]['first_seen'], pair[0]))
    selected_id = eligible[0][0] if eligible else None
    selected = copy.deepcopy(versions[selected_id]) if selected_id is not None else None
    origin = ('pending' if queue[selected_id]['first_seen'] < current_after_episode else 'new') if selected else None
    return {
        'candidate': selected,
        'candidate_id': selected_id,
        **({'lane': lane, 'requires_rebase': bool(selected and selected.get('parent') != current_id)} if lane else {}),
        'origin': origin,
        'selection_reason': 'oldest_unresolved_coverage_opportunity' if origin == 'pending'
                            else 'new_runtime_candidate' if selected else 'no_eligible_runtime_candidate',
        'deferred_candidate_ids': [candidate_id for candidate_id, _ in eligible[1:]],
        'skipped_candidates': skipped,
    }
