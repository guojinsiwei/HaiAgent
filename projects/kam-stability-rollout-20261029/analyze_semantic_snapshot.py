"""Reproduce the semantic exploration audit from the immutable local snapshot."""
from pathlib import Path
from collections import Counter
import json, hashlib

ROOT = Path(__file__).resolve().parent
SNAP = ROOT / 'semantic-audit-snapshot'
def read(p):
    return json.loads(p.read_text(encoding='utf-8'))
manifest = read(SNAP / 'snapshot-manifest.json')
for name, entry in manifest['files'].items():
    assert hashlib.sha256((SNAP / name).read_bytes()).hexdigest() == entry['sha256'], name
totals, events, roles, triggers, decisions, verdicts = (Counter() for _ in range(6))
cases, lagging, failures, tasks = [], [], [], []
for p in sorted(SNAP.rglob('controller.json')):
    s = read(p)
    benchmark = p.relative_to(SNAP).parts[1]
    totals['controllers'] += 1
    totals['tasks_with_actions'] += bool(s['transitions'])
    totals['transitions'] += len(s['transitions'])
    totals['semantic_records'] += len(s['semanticTrace']['records'])
    totals['semantic_segments'] += len(s['semanticTrace']['segments'])
    last_converter = None
    for e in s['events']:
        events[e['type']] += 1
        if e['type'] == 'role_applied':
            roles[e['role'] + ':' + str(e.get('stage'))] += 1
        if e['type'] == 'semantic_trace_updated':
            last_converter = e['step']
        if e['type'] == 'semantic_replan_queued':
            triggers[e['trigger']['kind']] += 1
        if e['type'] == 'role_unavailable':
            failures.append({'task': p.parent.name, **e})
        if e['type'] == 'structured_context_supplied' and e['role'] == 'planner' and e['step'] > 0:
            totals['postinitial_planner_contexts'] += 1
            if last_converter is None or last_converter < e['step']:
                lagging.append({'task': p.parent.name, 'step': e['step'], 'converter_step': last_converter})
    for h in s['planner']['history']:
        if h['from']:
            decisions['switch' if h['from'] != h['to'] else h.get('recovery_kind', 'retain')] += 1
    for f in s['feedback']:
        if f.get('role') == 'monitor':
            verdicts[f['verdict']] += 1
    rx = s['routeExecution']
    for a in rx['history'] + ([rx['active']] if rx['active'] else []):
        actual = [s['evidence'][eid] for eid in a.get('implementation_evidence_ids', [])]
        # Independently check the ordered contract against recorded native operations.
        ops = [op for e in actual for op in e['action']['operations']]
        cursor = 0
        for expected in a['contract']['action_pattern']:
            while cursor < len(ops) and not (ops[cursor]['op'] == expected['op'] and ops[cursor].get('args', []) == expected.get('args', [])):
                cursor += 1
            assert cursor < len(ops), (p.parent.name, expected)
            cursor += 1
        cases.append({'task': p.parent.name, 'benchmark': benchmark, 'instruction': s['instruction'],
                      'attempt': a, 'actual_evidence': actual, 'native_pattern_independently_matched': True,
                      'official_result': read(p.parent / 'result.json') if (p.parent / 'result.json').exists() else None})
    tasks.append({'task': p.parent.name, 'benchmark': benchmark, 'step': s['step'],
                  'counts': rx['counts'], 'pending': s['planner']['pending']})
result = {'snapshot_started': manifest['started'], 'snapshot_finished': manifest['finished'],
          'hash_verified_files': len(manifest['files']), 'totals': totals, 'events': events,
          'roles': roles, 'queued_triggers': triggers, 'postinitial_decisions': decisions,
          'monitor_verdicts': verdicts, 'lagging_planner_contexts': lagging,
          'role_unavailable': failures, 'tasks': tasks, 'switch_cases': cases}
out = ROOT / 'receipts' / 'semantic-audit-analysis.json'
out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps({'totals': totals, 'decisions': decisions, 'switch_cases': len(cases),
                  'lagging_contexts': len(lagging), 'output': str(out)}, ensure_ascii=False))
