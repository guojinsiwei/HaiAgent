"""Read-only audit of completed trials. No model calls or benchmark actions."""
from pathlib import Path
import collections
import hashlib
import importlib.util
import json
import statistics
import sys
import time

P = Path('/data/share/lizh639')
Q = P / 'suz-two-bench-unbounded-20261027'
sys.path.insert(0, str(Q))
spec = importlib.util.spec_from_file_location('read_only_dispatch', Q / 'dispatch_two_bench_r17_guarded.py')
dispatch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dispatch)


def read(path, default=None):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {} if default is None else default


def lines(path):
    if not path.exists():
        return []
    result = []
    with path.open() as stream:
        for line in stream:
            try:
                result.append(json.loads(line))
            except ValueError:
                pass
    return result


def structured(value):
    if isinstance(value, dict):
        return value
    text = str(value).strip()
    if text.startswith('```'):
        text = text.split('\n', 1)[-1].rsplit('```', 1)[0].strip()
    try:
        return json.loads(text)
    except ValueError:
        return {}


state = read(Q / 'queue-state.json')['rows']
jobs = read(Q / 'comparison-jobs.json')
snapshot_time = time.time()
index = [dict(key=key, job=jobs[int(key)], queue_row=row)
         for key, row in state.items()
         if jobs[int(key)]['method'] == 'suz' and row['stage'] == 'scored']
cases = []
for selected in index:
    key, job, row = selected['key'], selected['job'], selected['queue_row']
    root = dispatch.out(job)
    result = read(root / 'result.json')
    controller = read(root / 'controller.json')
    events = lines(root / 'mechanisms.jsonl')
    agent = lines(root / 'agent.jsonl')
    last_charges = {}
    for entry in lines(root / 'cost-ledger.jsonl'):
        last_charges[entry.get('shared_id') or entry.get('id')] = entry
    role_requests = collections.Counter()
    role_cost = collections.Counter()
    role_seconds = collections.Counter()
    for entry in last_charges.values():
        role = entry.get('role', 'unknown')
        role_requests[role] += 1
        role_cost[role] += entry.get('charge_cny', 0)
        role_seconds[role] += entry.get('elapsed_seconds', 0)
    role_success = collections.Counter(e.get('role') for e in events if e.get('type') == 'role_applied')
    rejected = collections.Counter()
    monitor = collections.Counter()
    monitor_records = []
    solver_outputs = []
    for entry in agent:
        if entry.get('event') == 'role_protocol_rejected':
            rejected[(entry.get('role'), entry.get('reason'))] += 1
        if entry.get('event') == 'role_output' and entry.get('role') == 'monitor':
            parsed = structured(entry.get('output'))
            monitor[parsed.get('verdict', 'unparsed')] += 1
            monitor_records.append(parsed)
        if entry.get('event') == 'solver_output':
            solver_outputs.append(entry)
    applied_monitor = role_success.get('monitor', 0)
    routes = [e for e in events if e.get('type') in ['semantic_route_selected', 'semantic_route_switched']]
    switches = [e for e in routes if e.get('type') == 'semantic_route_switched']
    feedback = [e for e in events if e.get('type') == 'route_goal_feedback']
    switch_details = []
    for switch in switches:
        later = [e for e in events if e.get('step', -1) >= switch.get('step', 0)]
        actions = [e for e in later if e.get('type') == 'action_dispatched'][:3]
        next_feedback = next((e for e in feedback if e.get('step', -1) > switch.get('step', 0)
                              and e.get('route_id') == switch.get('to')), None)
        switch_details.append(dict(switch=switch, first_actions=actions, next_route_feedback=next_feedback))
    act = [e for e in events if e.get('type') == 'action_dispatched']
    first_candidate = next((e.get('step') for e in events if e.get('type') == 'completion_candidate_recorded'), None)
    before = sum(e.get('step', 0) < first_candidate for e in act) if first_candidate is not None else len(act)
    after = len(act) - before
    actual_commands = []
    for e in controller.get('transitions', []):
        action = e.get('action', {})
        actual_commands.append(action.get('arguments', {}).get('command', ''))
    repeats = collections.Counter(c for c in actual_commands if c)
    paired = {}
    for method in ['vlaa_gui', 'asm', 'agent_s1_fixed']:
        pair = next(((other_key, other_job) for other_key, other_job in enumerate(jobs)
                     if other_job['method'] == method and other_job['benchmark'] == job['benchmark']
                     and other_job['task'] == job['task']), None)
        if pair:
            other_key, other_job = pair
            other_row = state[str(other_key)]
            paired[method] = {k: other_row.get(k) for k in ['stage', 'score']}
    cases.append(dict(key=key, benchmark=job['benchmark'], task=job['task'], root=str(root),
         result=result, instruction=controller.get('instruction'), score=row.get('score'),
         result_sha256=hashlib.sha256((root / 'result.json').read_bytes()).hexdigest(),
         event_counts=dict(collections.Counter(e.get('type') for e in events)),
         role_applied=dict(role_success), role_protocol_rejected=[dict(role=k[0], reason=k[1], count=n) for k,n in rejected.items()],
         role_requests=dict(role_requests), role_cost=dict(role_cost), role_seconds=dict(role_seconds),
         monitor_output_verdicts=dict(monitor), monitor_applied=applied_monitor,
         planner_unavailable=[e for e in events if e.get('type') == 'semantic_planner_unavailable'],
         initial_route=next((e for e in routes if e.get('type') == 'semantic_route_selected'), None),
         planner_switches=switch_details, route_feedback=feedback,
         replan_triggers=dict(collections.Counter(e.get('trigger', {}).get('kind') for e in events if e.get('type') == 'semantic_replan_queued')),
         loop_candidates=[e for e in events if e.get('type') == 'loop_candidate'],
         memory_effects=controller.get('memoryEffects'),
         memory_associations=[e for e in events if e.get('type') == 'semantic_memory_action_association'],
         visual_warnings=[e for e in events if e.get('type', '').startswith('visual_warning')],
         first_completion_candidate_step=first_candidate, actions_before_candidate=before, actions_after_candidate=after,
         repeated_commands=[dict(command=c, count=n) for c,n in repeats.most_common(5) if n >= 3],
         paired_baselines=paired, monitor_examples=monitor_records[-2:]))


def aggregate(rows):
    ec, rc, rq, cost, seconds, rejected, monitor, triggers, feedback = (collections.Counter() for _ in range(9))
    for case in rows:
        ec.update(case['event_counts']); rc.update(case['role_applied']); rq.update(case['role_requests'])
        cost.update(case['role_cost']); seconds.update(case['role_seconds']); monitor.update(case['monitor_output_verdicts'])
        triggers.update(case['replan_triggers'])
        for entry in case['role_protocol_rejected']:
            rejected[(entry['role'], entry['reason'])] += entry['count']
        for entry in case['route_feedback']:
            feedback[entry.get('outcome')] += 1
    switching = [r for r in rows if r['planner_switches']]
    return dict(tasks=len(rows), passed=sum(r['score'] >= 1 for r in rows),
        scored_partial=sum(0 < r['score'] < 1 for r in rows), event_counts=dict(ec), role_applied=dict(rc),
        role_requests=dict(rq), role_cost=dict(cost), role_model_seconds=dict(seconds),
        monitor_output_verdicts=dict(monitor), replan_triggers=dict(triggers), route_feedback=dict(feedback),
        initial_plan_tasks=sum(bool(r['initial_route']) for r in rows),
        switching_tasks=len(switching), switching_passed=sum(r['score']>=1 for r in switching),
        unswitched_tasks=len(rows)-len(switching), unswitched_passed=sum(r['score']>=1 for r in rows if not r['planner_switches']),
        planner_unavailable_tasks=sum(bool(r['planner_unavailable']) for r in rows),
        loop_candidate_tasks=sum(bool(r['loop_candidates']) for r in rows),
        memory_binding_tasks=sum(bool(r['memory_effects']) for r in rows),
        visual_warning_tasks=sum(any(e['type']=='visual_warning_admitted' for e in r['visual_warnings']) for r in rows),
        actions_before_completion=sum(r['actions_before_candidate'] for r in rows),
        actions_after_completion=sum(r['actions_after_candidate'] for r in rows),
        role_protocol_rejected=[dict(role=k[0], reason=k[1], count=n) for k,n in rejected.most_common()],
        stop_reasons=dict(collections.Counter(str(r['result'].get('agent_status')) for r in rows)))


summary = {bench: aggregate([r for r in cases if r['benchmark'] == bench])
           for bench in ['osworld', 'webarena_verified']}
summary['all'] = aggregate(cases)
audit = dict(time=snapshot_time, model_calls=0, gui_actions=0, running_tasks_untouched=True,
             frozen_input=index, summary=summary, cases=cases,
             limitations=['Route feedback and monitor verdicts are model judgments, not official intermediate scoring',
                          'Memory associations log declared context; they do not establish causal improvements',
                          'No method ablation or new paid inference performed'])
out = Q / 'audit/solver-planner-20261028'
out.mkdir(parents=True, exist_ok=True)
(out / 'audit.json').write_text(json.dumps(audit, ensure_ascii=False, indent=2))
print(json.dumps(dict(path=str(out/'audit.json'), time=snapshot_time, summary=summary), ensure_ascii=False))
