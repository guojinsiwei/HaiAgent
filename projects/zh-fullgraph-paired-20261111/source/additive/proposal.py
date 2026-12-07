"""Lossless proposal compatibility. Normalize syntax, never invent evidence."""
from copy import deepcopy


def normalize_proposal(reply, lane):
    if not isinstance(reply, dict):
        return reply, []
    out = deepcopy(reply)
    changes = []
    key = 'task_experiences' if lane == 'task' else 'collaboration_experiences'
    for alias in ('record', 'records', 'experiences'):
        if alias not in out:
            continue
        records = out.pop(alias)
        records = [records] if isinstance(records, dict) else records
        existing = out.get(key)
        existing = [existing] if isinstance(existing, dict) else existing
        if key in out and existing != records:
            raise ValueError('conflicting experience fields: ' + key + ' and ' + alias)
        out[key] = records
        changes.append(alias + ' -> ' + key)
    if isinstance(out.get(key), dict):
        out[key] = [out[key]]
        changes.append(key + ': object -> list')
    for record in out.get(key, []) if isinstance(out.get(key), list) else []:
        if not isinstance(record, dict):
            continue
        if 'avoid_when' not in record or record['avoid_when'] is None:
            record['avoid_when'] = ''
            changes.append('absent optional avoid_when -> empty string')
        for field in ('condition', 'lesson', 'avoid_when'):
            value = record.get(field)
            if isinstance(value, list) and all(isinstance(item, str) for item in value):
                record[field] = '; '.join(value)
                changes.append(field + ': string list -> text')
        if isinstance(record.get('sources'), dict):
            record['sources'] = [record['sources']]
            changes.append('sources: object -> list')
        for source in record.get('sources', []) if isinstance(record.get('sources'), list) else []:
            if not isinstance(source, dict):
                continue
            steps = source.get('steps')
            if type(steps) is int or isinstance(steps, str):
                steps = [steps]
            if isinstance(steps, list):
                converted = [int(s) if isinstance(s, str) and s.isascii() and s.isdecimal() else s for s in steps]
                if converted != source.get('steps'):
                    changes.append('step IDs -> integer list (still validated against raw trajectory)')
                source['steps'] = converted
    graph = out.get('graph')
    if lane == 'workflow' and isinstance(graph, dict):
        # Description metadata is not executable. Unknown executable fields still fail validation.
        for obj in [graph, *graph.get('nodes', [])] if isinstance(graph.get('nodes'), list) else [graph]:
            if not isinstance(obj, dict):
                continue
            for field in ('description', 'reason', 'rationale', 'comment'):
                if field in obj:
                    obj.pop(field)
                    changes.append('remove graph annotation ' + field)
        if graph.get('hook')!='agent_main' and 'max_visits' not in graph:
            graph['max_visits'] = 32
            changes.append('default graph max_visits=32')
        for node in graph.get('nodes', []) if isinstance(graph.get('nodes'), list) else []:
            if not isinstance(node, dict):
                continue
            if graph.get('hook')!='agent_main' and 'when' not in node:
                node['when'] = 'always'
                changes.append('default node predicate=always')
            for field in ('role', 'when'):
                if isinstance(node.get(field), str):
                    cleaned = node[field].strip().lower()
                    if cleaned != node[field]:
                        changes.append('canonical node ' + field)
                    node[field] = cleaned
    # Presence of a complete edit is authoritative; contradictory no_change is a syntax issue.
    if out.get('decision') in (None, 'no_change') and (out.get(key) or (out.get('decision') is None and graph is not None)):
        out['decision'] = 'propose'
        changes.append('explicit edit -> decision=propose')
    return out, changes
