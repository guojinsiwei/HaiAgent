"""Read-only analysis of downloaded native trajectory receipts; no model or shell actions."""
from pathlib import Path
from collections import Counter, defaultdict
import json, hashlib

BASE = Path(__file__).resolve().parent
CORPUS = BASE / 'corpus'
manifest = json.loads((CORPUS / 'manifest.json').read_text(encoding='utf8'))
report = []
for trial in manifest['trials']:
    if trial['kind'] == 'preflight':
        continue
    root = CORPUS / trial['relative']
    events = []
    for log in root.glob('agent/live/kz/*.jsonl'):
        for lineno, line in enumerate(log.read_text(encoding='utf8').splitlines(), 1):
            try:
                item = json.loads(line)
                item['_source'] = str(log.relative_to(BASE))
                item['_line'] = lineno
                events.append(item)
            except ValueError:
                pass
    events.sort(key=lambda e: (e.get('time', ''), e.get('commitSeq', 0), e.get('eventIndex', 0)))
    if not events:
        continue
    bycmd = defaultdict(list)
    plans, failed, current = [], [], None
    for e in events:
        if e.get('event') == 'outcome':
            r = e.get('evidence') or {}
            if r.get('executed'):
                bycmd[r.get('command', '')].append((e, r))
        if e.get('event') == 'role_request' and e.get('role') == 'semantic_planner':
            current = {'source': e['_source'], 'request_line': e['_line'], 'time': e['time'], 'payload': e['payload']}
            plans.append(current)
        if e.get('event') == 'role_response' and e.get('role') == 'semantic_planner' and current:
            current['response_line'] = e['_line']
            try:
                current['answer'] = json.loads(e['output'])
            except ValueError:
                current['answer'] = None
        if e.get('event') == 'semantic_plan_failed' and current:
            current['error'] = e.get('error')
            current['error_line'] = e['_line']
            missing = []
            for idx, route in enumerate((current.get('answer') or {}).get('new_routes', [])):
                missing.append({'index': idx, 'missing': [k for k in ['hypothesis','mechanism','target','steps','progress_signal','abandon_when','evidence_ids'] if k not in route]})
            current['missing_fields'] = missing
            failed.append({k: current.get(k) for k in ['request_line','response_line','error_line','time','error','missing_fields']})
    groups = []
    for cmd, pairs in sorted(bycmd.items(), key=lambda x: -len(x[1]))[:10]:
        signature = lambda r: (r.get('exitCode'), r.get('stdout'), r.get('stderr'), r.get('before'), r.get('after'))
        gs = Counter(signature(r) for _,r in pairs)
        groups.append({'command': cmd, 'executions': len(pairs), 'unique_call_ids': len({r.get('callId') for _,r in pairs}),
                       'successful_complete': sum(r.get('complete') and r.get('exitCode') == 0 for _,r in pairs),
                       'same_receipt_and_workspace_max': max(gs.values()),
                       'scope_values': dict(Counter(r.get('before') for _,r in pairs)),
                       'routes': dict(Counter(r.get('semanticRoute') for _,r in pairs)),
                       'first': {'id': pairs[0][1]['id'], 'line': pairs[0][0]['_line']},
                       'last': {'id': pairs[-1][1]['id'], 'line': pairs[-1][0]['_line']}})
    event_counts = Counter(e.get('event') for e in events)
    switches = [e for e in events if e.get('event') == 'semantic_route_switched']
    switch_outcomes = []
    for e in switches:
        later = [x for x in events if x.get('event') == 'outcome' and (x.get('evidence') or {}).get('semanticRoute') == e['to'] and x.get('time','') >= e['time']]
        switch_outcomes.append({'from':e['from'],'to':e['to'],'source':e.get('source'),'line':e['_line'],
                                'next_executed': [{'line': x['_line'], 'id': x['evidence']['id'], 'command': x['evidence']['command']} for x in later[:2]]})
    report.append({'trial': trial['relative'],'kind':trial['kind'],'task':trial['task'],'arm':(trial.get('row') or {}).get('arm'),
                   'outcomes':sum(len(x) for x in bycmd.values()),'command_unique':len(bycmd),
                   'planner_calls':len(plans),'planner_errors':dict(Counter(x['error'] for x in failed)),
                   'failed_plans':failed,'replan_triggers':dict(Counter(e.get('trigger',{}).get('kind') for e in events if e.get('event')=='semantic_replan_queued')),
                   'switch_sources':dict(Counter(e.get('source') for e in switches)),
                   'gates':dict(Counter(e.get('decision',{}).get('reason') for e in events if e.get('event')=='gate')),
                   'monitor_verdicts':dict(Counter(e.get('review',{}).get('verdict') for e in events if e.get('event')=='monitor_review')),
                   'event_counts':dict(event_counts),'frequent_commands':groups,'switch_outcomes':switch_outcomes})

(BASE / 'semantic-raw-summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
print(json.dumps([{'trial':r['trial'],'outcomes':r['outcomes'],'unique':r['command_unique'],'plan':r['planner_calls'],'errors':r['planner_errors'],'top_repeat':r['frequent_commands'][0]['executions'] if r['frequent_commands'] else 0} for r in report], ensure_ascii=False, indent=2))
