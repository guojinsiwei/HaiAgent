"""Read-only experiment audit. Writes a separate evidence report, no model calls."""
import collections
import json
import pathlib
import re
import time

P = pathlib.Path('/data/share/lizh639')
N = P / 'suz-v04-android30-20261027'

def read(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}

def jsonlines(path):
    try:
        with path.open() as f:
            for line in f:
                try:
                    yield json.loads(line)
                except ValueError:
                    pass
    except OSError:
        pass

def analyze(out, cohort, method, benchmark, task):
    cfg = read(out / 'run-config.json')
    result = read(out / 'result.json')
    cap = cfg.get('max_steps')
    agent = list(jsonlines(out / 'agent.jsonl'))
    solver = [r for r in agent if r.get('event') == 'solver_output']
    common = [r for r in agent if r.get('event') == 'common_opencua_step']
    method_events = list(jsonlines(out / 'method-events.jsonl'))
    last = method_events[-1] if method_events else {}
    raw = last.get('raw') if method_events else (solver[-1].get('output') if solver else '')
    raw = raw if isinstance(raw, str) else ''
    info = last.get('info', {})
    opencua_info = info.get('opencua_info', info)
    original = opencua_info.get('original_code', '')
    if not original:
        blocks = re.findall(r'```[^\n]*\n(.*?)```', raw, re.S)
        original = blocks[-1] if blocks else ''
    step_header = re.search(r'^\s*#+\s*Step\s*:?\s*(\d+)', raw, re.M | re.I)
    model_step = int(step_header[1]) if step_header else None
    calls = len(common) if common else len(solver)
    event_step = last.get('step')
    status = result.get('agent_status') or next((r.get('reason') for r in reversed(agent) if r.get('event') == 'stopped'), '') or ''
    stopped = bool(result) or any(r.get('event') == 'stopped' for r in agent)
    forced_fail = last.get('actions') == ['FAIL'] or status == 'Solver stopped without completion'
    normal_action = bool(original.strip()) and 'computer.terminate' not in original.lower() and original.strip() not in ['FAIL', 'DONE']
    count_reached = bool(cap and (calls >= cap or (isinstance(event_step, int) and event_step >= cap)))
    confirmed = False
    evidence = []
    if stopped and cap and forced_fail and normal_action and count_reached:
        confirmed = True
        evidence.append('normal_solver_action_replaced_by_FAIL_at_counter_limit')
    header_at_cap = bool(cap and ((model_step is not None and model_step >= cap)
                                 or (isinstance(event_step, int) and event_step >= cap)))
    success_submission = bool(re.search(r'computer\.terminate\s*\([^)]*(?:success|done)', raw, re.I))
    if (stopped and header_at_cap and success_submission
            and status in ['Solver stopped without completion', 'executor_limit_or_protocol_stop']):
        confirmed = True
        evidence.append('successful_termination_replaced_by_FAIL_at_limit')
    if (stopped and header_at_cap
            and status == 'Solver did not produce an active verification action after bounded requery'
            and any(e.get('event') == 'verification_action_rejected'
                    and e.get('reason') == 'FAIL instead of pending inspection' for e in agent[-15:])):
        confirmed = True
        evidence.append('forced_FAIL_at_limit_masked_as_verification_requery_failure')
    if stopped and status in ['step_limit', 'prediction limit reached']:
        confirmed = True
        evidence.append('explicit_step_limit_status')
    if (stopped and cap and result.get('executed_batches', 0) >= cap
            and not result.get('error') and not result.get('grading_error')
            and status not in ['solver_declared_done', 'solver_declared_fail', 'visually_accepted']
            and not any(x in status.lower() for x in ['budget', 'wall-time', 'transport', 'incomplete', 'protocol'])):
        confirmed = True
        evidence.append('outer_action_loop_exhausted')
    ambiguous = bool(stopped and cap and count_reached and not confirmed and status not in ['solver_declared_done', 'solver_declared_fail', 'visually_accepted'])
    score = result.get('official_score')
    return dict(cohort=cohort, method=method, benchmark=benchmark, task=task,
                run=str(out), cap=cap, has_result=bool(result), score=score,
                status=status, solver_calls=calls, model_step=model_step, method_step=event_step,
                executed_batches=result.get('executed_batches'), confirmed_cap_stop=confirmed,
                cap_stop_unpassed=confirmed and isinstance(score, (int, float)) and score < 1,
                cap_stop_passed=confirmed and isinstance(score, (int, float)) and score >= 1,
                cap_stop_ungraded=confirmed and not isinstance(score, (int, float)),
                ambiguous_at_cap=ambiguous, evidence=evidence,
                error=result.get('error') or result.get('grading_error'))

rows = []
for job in read(P / 'gui-deadline600-20261027/jobs.json'):
    m, b, task = job['method'], job['benchmark'], job['task']
    root = P / ('suz-semantic-3bench-20261027' if m == 'suz' else 'gui-methods-3x80-20261026/opencua-r1')
    env = root / 'environments' / b
    if m != 'suz':
        env /= m
    out = env / ('runs/androidworld' if b == 'androidworld' else 'runs') / m / task
    rows.append(analyze(out, 'matched50', m, b, task))

for job in read(N / 'environments/androidworld/task-manifest.json')['tasks']:
    task = job['id']
    fixed = N / 'environments/initialization-r2/runs/androidworld/suz' / task
    original = N / 'environments/androidworld/runs/androidworld/suz' / task
    rows.append(analyze(fixed if fixed.exists() else original, 'v04_android30', 'suz_v04', 'androidworld', task))

# Bare-baseline experiment: latest actual started attempt per task, not archived copies.
B = P / 'opencua-baseline-516-20261026'
attempts = collections.defaultdict(list)
for env in B.iterdir():
    if not env.is_dir() or not any(env.name.startswith(x) for x in ['osworld', 'androidworld', 'webarena_verified']):
        continue
    b = next((x for x in ['osworld', 'androidworld', 'webarena_verified'] if env.name.startswith(x)), None)
    base = env / ('runs/androidworld' if b == 'androidworld' else 'runs') / 'opencua_baseline'
    for out in base.glob('*'):
        if not out.is_dir() or not (out / 'run-config.json').exists():
            continue
        worker = read(out / 'worker-status.json')
        result = read(out / 'result.json')
        start = worker.get('started') or result.get('started') or (out / 'run-config.json').stat().st_mtime
        attempts[b, out.name].append((start, out))
bare_history = []
for (b, task), candidates in attempts.items():
    candidates.sort(key=lambda x: (x[0], str(x[1])))
    rows.append(analyze(candidates[-1][1], 'bare516_latest', 'opencua_baseline', b, task))
    for _, out in candidates:
        r = analyze(out, 'bare516_all_attempts', 'opencua_baseline', b, task)
        if r['confirmed_cap_stop']:
            bare_history.append(r)

summary = {}
for r in rows:
    key = '/'.join([r['cohort'], r['method'], r['benchmark']])
    s = summary.setdefault(key, dict(tasks=0, results=0, scored=0, cap_stopped=0, cap_unpassed=0, cap_passed=0, cap_ungraded=0, ambiguous=0))
    s['tasks'] += 1
    s['results'] += r['has_result']
    s['scored'] += isinstance(r['score'], (int, float))
    s['cap_stopped'] += r['confirmed_cap_stop']
    s['cap_unpassed'] += r['cap_stop_unpassed']
    s['cap_passed'] += r['cap_stop_passed']
    s['cap_ungraded'] += r['cap_stop_ungraded']
    s['ambiguous'] += r['ambiguous_at_cap']
report = dict(time=time.time(), timezone='Asia/Shanghai', summary=summary, rows=rows,
              bare_history_confirmed=bare_history,
              definition='Observed forced stop at configured counter, with normal nonterminal proposed action, or explicit iteration exhaustion; no claim that extra steps would succeed.')
(N / 'step-limit-audit.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
print(json.dumps(summary, ensure_ascii=False, indent=2))
print('AMBIGUOUS', json.dumps([r for r in rows if r['ambiguous_at_cap']], ensure_ascii=False)[:12000])
