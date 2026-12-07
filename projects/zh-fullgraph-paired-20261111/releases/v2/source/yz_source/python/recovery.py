"""Deterministic protocol projection; no semantic acceptance or invented references."""
import copy
from .protocol_normalization import normalize_plan


def _short(value, limit):
    if not isinstance(value, str) or len(value) <= limit:
        return value
    marker=' [description shortened; raw archived]'
    return value[:max(0, limit-len(marker))] + marker


def normalize_role_value(role, stage, value, context=None):
    result = copy.deepcopy(value)
    if not isinstance(result, dict):
        return result
    if role == 'planner':
        # Preserve native route IDs, evidence and controller validation.
        for field in ('routes', 'new_routes'):
            if isinstance(result.get(field), list):
                result[field] = [normalize_plan(row) if isinstance(row, dict) else row
                                 for row in result[field]]
    if role=='critic' and stage=='verdict' and context:
        # Revision is transport metadata bound to this exact request, not model
        # evidence. Never change an explicitly supplied (possibly stale) revision.
        revision=context.get('payload',{}).get('answer_revision')
        if revision is not None:
            for row in result.get('assessments',[]):
                if isinstance(row,dict) and row.get('basis')=='answer':
                    row.setdefault('answer_revision',revision)
    if role == 'converter':
        keys = ['current_state', 'transitions', 'segments']
        if not all(key in result for key in keys):
            return result
        result = {key: result[key] for key in keys}
        current = result.get('current_state')
        if isinstance(current, dict):
            fields = ['frame_id', 'app', 'surface', 'visible_facts', 'unknowns']
            if all(key in current for key in fields):
                result['current_state'] = {key: current[key] for key in fields}
                current = result['current_state']
                current['app'] = _short(current['app'], 160)
                current['surface'] = _short(current['surface'], 512)
        for row in [result.get('current_state')] + (result.get('transitions') or []):
            if not isinstance(row, dict):
                continue
            for key in ['visible_facts', 'unknowns', 'observed_changes', 'unchanged']:
                notes = row.get(key)
                if isinstance(notes, list):
                    # Preserve all supplied notes by joining overflow, never drop uncertainties.
                    packed = notes[:7] + ['; '.join(notes[7:])] if len(notes) > 8 and all(isinstance(x,str) for x in notes) else notes
                    row[key] = [_short(note, 400) for note in packed]
            if 'operation' in row:
                row['operation'] = _short(row['operation'], 640)
        fields = ['evidence_id','before_frame_id','after_frame_id','operation','observed_changes','unchanged','unknowns']
        for index, row in enumerate(result.get('transitions') or []):
            if isinstance(row, dict) and all(key in row for key in fields):
                result['transitions'][index] = {key: row[key] for key in fields}
        for index, row in enumerate(result.get('segments') or []):
            if isinstance(row, dict) and 'summary' in row and 'evidence_ids' in row:
                result['segments'][index] = dict(summary=_short(row['summary'],1000),evidence_ids=row['evidence_ids'])
    # Do not repair missing E/F/K/G citations or upgrade a decision to acceptance.
    if role == 'critic' and stage == 'check':
        result['decision'] = {'observed':'complete','needs_inspection':'continue','needs_revision':'mismatch'}.get(result.get('decision'),result.get('decision'))
    if role == 'planner' and isinstance(result.get('route_feedback'),dict):
        for row in result['route_feedback'].get('checks',[]):
            if isinstance(row,dict) and row.get('status') in ['pending','incomplete','not_yet_done']:
                row['status']='unknown'
    return result
