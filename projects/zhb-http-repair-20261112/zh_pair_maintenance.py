"""Keep the registered ZH full Graph pair moving from verified checkpoints."""
import argparse
import ast
from contextlib import closing
import fcntl
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time


W = Path(__file__).resolve().parent
if W.name=='engineering-gap-audit-20261111':W=W.parent
STATE = W / 'zh-pair-maintenance'
ROOT = W.parent / 'zh-fullgraph-paired-20261111'
OLD = ROOT / 'releases/v2'
PREVIOUS = ROOT / 'releases/v3'
V2 = ROOT / 'releases/v4'
B_RELEASE = ROOT / 'releases/v5-b-audit-20261112'
B_ROOT = W.parent / 'zh-b-fullgraph-reset-20261112' / 'B'
ARM_ROOTS = {'A': ROOT / 'A', 'B': B_ROOT}
RELEASES = (str(OLD), str(PREVIOUS), str(V2), str(B_RELEASE))
NATIVE = V2 / 'batch.py'
FROZEN = W.parent / 'frozen-baselines-20261109'
PY = W.parent / 'suz-osworld20-20261023/.venv/bin/python'
LOADER = W.parent / 'cm-live-validation-20261103/run_with_credential.py'
BENCHMARKS = ('osworld_verified', 'webarena_verified')
LANES = tuple(f'{a}/{b}' for a in 'AB' for b in BENCHMARKS)
BUDGETS = {
    b: W.parent / 'jz-live-validation-20261104' / name / 'budget.sqlite'
    for b, name in zip(BENCHMARKS, ('osworld-six-glm-20261107', 'webarena-lite-solver-glm-20261107'))
}
MARKERS = ('USER-STOP.json', 'MAINTENANCE-HOLD.json', 'ENGINEERING-HOLD.json')
RESUMABLE = {'running', 'waiting_capacity', 'waiting_dependency', 'learning',
             'draining_engineering_failure', 'engineering_hold'}
LIMIT_REASON = 'main workflow aborted: main workflow: solver call limit'
ROLE_RECEIPT_REASON = 'main workflow record rejected: main workflow: role failure requires native error'
RETRIEVAL_RECEIPT_REASON = 'main workflow record rejected: main workflow: role result differs from native acceptance'
TRANSPORT_STOP = re.compile(r'model transport failed; charge remains reserved: ([A-Za-z_]\w*); bounded recovery exhausted or disabled')
HTTP_TRANSPORT_STOP = re.compile(r'model transport failed; charge remains reserved: HTTP (502|503|504); bounded recovery exhausted or disabled')
NATIVE_STOP_PREFIXES = (
    'RuntimeError: native_protocol_or_engineering_stop: ',
    'RuntimeError: RuntimeError: native_protocol_or_engineering_stop: ',
)
LIMIT_ERRORS = {prefix + LIMIT_REASON for prefix in NATIVE_STOP_PREFIXES}
FATAL_PROOF = (ValueError, KeyError, TypeError, OSError, sqlite3.Error, subprocess.SubprocessError)


import importlib.util as _hotfix_import
_hotfix_path=Path('/data/share/lizh639/server-experiment-patrol-20261110/engineering-hotfix-20261111b/resilient_docker_read.py')
_hotfix_spec=_hotfix_import.spec_from_file_location('verified_docker_read',_hotfix_path)
_hotfix_module=_hotfix_import.module_from_spec(_hotfix_spec);_hotfix_spec.loader.exec_module(_hotfix_module)
subprocess=_hotfix_module.subprocess

def read(p):
    return json.loads(p.read_text(encoding='utf-8'))


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)



import sys as _proof_sys
_proof_sys.path.append('/data/share/lizh639/server-experiment-patrol-20261110/engineering-web-audit-20261111c')
import zero_init_proof as _zero_init
_proof_sys.path.append('/data/share/lizh639/server-experiment-patrol-20261110/zh-created-guard-20261111')
import zh_created_guard as _zh_created
import zh_initial_frame as _zh_frame
_proof_sys.path.append(str(W / 'zh-b-web-xvfb-20261112'))
import zh_web_xvfb as _zh_web

def http_transport_code(reason, lane):
    # Scope is deliberately restricted to the registered B/OS lane.
    if lane != lane_path('B/osworld_verified') or not isinstance(reason, str):
        return None
    matched = HTTP_TRANSPORT_STOP.fullmatch(reason)
    return matched[1] if matched else None


def verify_http_terminal_receipts(code, reserved, calls, events, responses):
    """Quarantine a closed HTTP failure, retaining all charges; never retry it."""
    require(code in ('502', '503', '504'), 'unsupported terminal HTTP code')
    require(len(reserved) == 1 and set(reserved) == {max(calls)},
            'HTTP failure must be the final single unresolved request')
    call_id = next(iter(reserved))
    require(reserved[call_id].get('status') == 'reserved'
            and not reserved[call_id].get('usage'), 'HTTP call already has model usage')
    require(not any(row.get('id') == call_id for row in responses),
            'HTTP call has an archived model response; reconcile before continuation')
    starts = [e for e in events if e.get('call_id') == call_id and e.get('phase') == 'completion_start']
    headers = [e for e in events if e.get('call_id') == call_id and e.get('phase') == 'response_headers']
    require(len(starts) == len(headers) == 1
            and headers[0].get('error_type') in tuple('HTTP/' + v + ':' + code for v in ('1.0', '1.1', '2'))
            and type(starts[0].get('time')) in (int, float)
            and type(headers[0].get('time')) in (int, float)
            and math.isfinite(starts[0]['time']) and math.isfinite(headers[0]['time'])
            and starts[0]['time'] <= headers[0]['time'],
            'HTTP status receipt is missing, conflicting, or not bound to the final call')


def terminal_reason(error, lane=None):
    if lane == lane_path(_zh_web.LANE) and _zh_web.timeout_reason(error):
        return error
    if error in (_zero_init.DOCKER_CREATE_TIMEOUT, 'RuntimeError: ' + _zh_frame.FRAME_READ_ERROR):
        return error
    if isinstance(error, str):
        for prefix in NATIVE_STOP_PREFIXES:
            if error.startswith(prefix):
                reason = error[len(prefix):]
                if http_transport_code(reason, lane):
                    return reason
                if reason in (LIMIT_REASON, ROLE_RECEIPT_REASON, RETRIEVAL_RECEIPT_REASON, 'provider reported network failure after usage settlement; no GUI action executed; bounded recovery exhausted or disabled', 'incomplete model output; no recovery allowance') or TRANSPORT_STOP.fullmatch(reason):
                    return reason
    return None


def write(p, data):
    tmp = p.with_name(f'.{p.name}.{os.getpid()}.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    tmp.replace(p)


def audit_event(lane, event, **details):
    with (STATE / (lane.replace('/', '-') + '.jsonl')).open('a', encoding='utf-8') as out:
        out.write(json.dumps(dict(at=time.time(), event=event, lane=lane, **details)) + '\n')
        out.flush()
        os.fsync(out.fileno())


def lane_path(key):
    arm, bench = key.split('/')
    return ARM_ROOTS[arm] / bench


def case_context(lane):
    return _zero_init.context(dict(globals(), ROOT=lane.parent.parent))


def hold(lane):
    return next((p / n for p in (W, FROZEN, ROOT, lane.parent.parent, lane.parent, lane, lane / 'arms/without_memory')
                 for n in MARKERS if (p / n).exists()), None)


def verify_registration(lane=None):
    auth = read(STATE / 'authorization.json')
    require(auth['root'] == str(ROOT) and tuple(auth['lanes']) == LANES, 'wrong registered scope')
    require(auth['arm_roots'] == {key: str(path) for key, path in ARM_ROOTS.items()},
            'wrong registered arm paths')
    require((ROOT / 'B').resolve() == B_ROOT, 'ZH_B link differs from its registered path')
    for path, digest in auth['pins'].items():
        p = Path(path)
        require(not p.is_symlink() and sha(p) == digest, f'input changed: {p.name}')
    if lane is not None:
        for name, digest in auth['lane_pins'][lane].items():
            require(sha(lane_path(lane) / name) == digest, f'registered lane changed: {name}')
    return auth


def process_snapshot():
    lanes = {lane: {'coordinators': [], 'workers': []} for lane in LANES}
    for p in Path('/proc').iterdir():
        if not p.name.isdigit():
            continue
        try:
            stat = (p / 'stat').read_text().rsplit(')', 1)[1].split()
            if stat[0] in ('Z', 'X'):
                continue
            args = (p / 'cmdline').read_bytes().decode(errors='replace').strip('\0').split('\0')
            if '--job' in args:
                job = Path(args[args.index('--job') + 1])
                for arm, root in ARM_ROOTS.items():
                    if root not in job.parents:
                        continue
                    bench = job.relative_to(root).parts[0]
                    key = f'{arm}/{bench}'
                    if key in lanes:
                        lanes[key]['workers'].append({'pid': int(p.name), 'state': stat[0]})
                    break
            elif str(Path(__file__).resolve()) in args and '--resume-lane' in args and args[-1] in lanes:
                lanes[args[-1]]['coordinators'].append({'pid': int(p.name), 'state': stat[0]})
            elif ('run' in args and '--benchmark' in args
                  and any(x.startswith(str(ROOT) + '/') and x.endswith('/batch.py') for x in args)):
                env = (p / 'environ').read_bytes().split(b'\0')
                arm = next((x.partition(b'=')[2].decode(errors='replace') for x in env
                            if x.startswith(b'ZH_PAIR_ARM_ROOT=')), '')
                lane = Path(arm).name + '/' + args[args.index('--benchmark') + 1]
                if lane in lanes and arm == str(lane_path(lane).parent):
                    lanes[lane]['coordinators'].append({'pid': int(p.name), 'state': stat[0]})
        except (FileNotFoundError, ProcessLookupError, PermissionError, IndexError):
            continue
    return lanes


class CaseAudit:
    def __init__(self, bench, allow_cleanup=False):
        self.bench = bench
        self.allow_cleanup = allow_cleanup
        self.resources = None

    def clean(self, ep):
        if self.resources is None:
            cmds = [['docker', 'ps', '-a', '--no-trunc', '--format', '{{.ID}} {{.Names}}']]
            if self.bench == 'webarena_verified':
                cmds.append(['docker', 'network', 'ls', '--no-trunc', '--format', '{{.ID}} {{.Name}}'])
            self.resources = set()
            for cmd in cmds:
                self.resources.update(subprocess.check_output(cmd, text=True, timeout=6).split())
        for name in ('container', 'container-intent', 'browser', 'browser-intent',
                     'site-containers', 'private-network', 'private-network-request'):
            p = ep / (name + '.json')
            if p.is_file():
                row = read(p)
                refs = {row.get('id'), row.get('name'), *row.get('ids', [])} - {None, ''}
                require(not refs & self.resources and not any(
                    re.fullmatch('[0-9a-f]{12,63}', ref)
                    and any(i.startswith(ref) for i in self.resources) for ref in refs
                ), f'case {ep.parent.name}: owned resource still present')

    def closed(self, case, result):
        ep = case / 'episode'
        require(read(ep / 'result.json') == result, f'case {case.name}: result mismatch')
        receipt = read(case / 'completion.json')
        require(receipt['status'] == result['status'] and receipt['score'] == result['official_score']
                and receipt['version_id'] == result['version_id'], f'case {case.name}: invalid completion')
        self.clean(ep)

    def terminal_failure(self, case, result):
        ep = case / 'episode'
        lane = case.parents[2]
        if lane == lane_path(_zh_web.LANE) and _zh_web.timeout_reason(result.get('error')):
            return _zh_web.closed_failure(case_context(lane), self, case, result)
        if result.get('error') == 'RuntimeError: ' + _zh_frame.FRAME_READ_ERROR:
            return _zh_frame.closed_failure(case_context(lane), self, case, result)
        if result.get('error') == _zero_init.DOCKER_CREATE_TIMEOUT:
            if self.bench == 'osworld_verified':
                return _zh_created.zh_closed(case_context(lane), self, case, result)
            return _zero_init.zh_closed(case_context(lane), self, case, result)
        reason = terminal_reason(result.get('error'), lane)
        require(result['status'] == 'engineering_failure' and result['official_score'] is None
                and reason, f'case {case.name}: unrecognized engineering stop')
        self.closed(case, result)
        stop = read(ep / 'non_model_stop.json')
        trajectory = read(ep / 'trajectory.json')
        require(stop['reason'] == reason and stop['submitted_fail'] is False
                and trajectory['task_id'] == case.name and trajectory['completed'] is False
                and trajectory['official_score'] is None and trajectory['outcome_status'] == 'engineering_failure',
                f'case {case.name}: missing termination or trajectory evidence')
        if reason == ROLE_RECEIPT_REASON:
            state = trajectory['native_state']['mainWorkflowExecution']
            host_result = next((row for row in reversed(trajectory['events'])
                                if row.get('event') == 'main_workflow_host_result'), {})
            require(state['status'] == 'aborted'
                    and state['reason'] == 'main workflow: role failure requires native error'
                    and host_result.get('type') == 'role' and host_result.get('outcome') == 'failure'
                    and host_result.get('skipped') is True
                    and host_result.get('skip_reason') == 'same_frame_role_failure',
                    f'case {case.name}: skipped role receipt is not bound to the native failure')
        if reason == RETRIEVAL_RECEIPT_REASON:
            native = trajectory['native_state']; state = native['mainWorkflowExecution']
            host = next((row for row in reversed(trajectory['events'])
                         if row.get('event') == 'main_workflow_host_result'), {})
            accepted = host.get('accepted_value', {})
            requested = accepted.get('frame_ids', [])
            require(lane == lane_path('B/webarena_verified')
                    and state['status'] == 'aborted'
                    and state['reason'] == 'main workflow: role result differs from native acceptance'
                    and host.get('type') == 'role' and host.get('role') == 'critic'
                    and host.get('stage') == 'verdict' and host.get('outcome') == 'success'
                    and host.get('run_id') == state['run_id'] and host.get('frame_id') == state['frame_id']
                    and accepted.get('decision') == 'retrieve' and bool(requested)
                    and any(event.get('type') == 'critic_evidence_requested'
                            and event.get('step') == state['step'] and event.get('frame_ids') == requested
                            for event in native['events']),
                    f'case {case.name}: retrieval receipt is not bound to native acceptance')
        job = read(case / 'execution.json')
        require(job['task']['task_id'] == case.name and job['benchmark'] == self.bench
                and job['version']['version_id'] == result['version_id']
                and trajectory['task_sha256'] == result['task_sha256']
                and job['executor_release'] in RELEASES and job['source_lock'] == sha(Path(job['executor_release']) / 'source-lock.json')
                and job['config_sha256'] == sha(lane / 'configs/without_memory.json'),
                f'case {case.name}: job identity mismatch')
        db = BUDGETS[self.bench]
        require(read(ep / 'run-config.json')['shared_budget']['path'] == str(db),
                f'case {case.name}: unexpected ledger')
        records = [json.loads(line) for line in (ep / 'cost-ledger.jsonl').read_text().splitlines() if line]
        calls = {record['id']: record for record in records}
        shared_ids = {record['shared_id'] for record in calls.values()}
        require(len(shared_ids) == len(calls) == result['model_requests'] > 0
                and all(x['status'] in ('settled', 'reserved') for x in calls.values()),
                f'case {case.name}: call records are incomplete')
        reserved = {x['id']: x for x in calls.values() if x['status'] == 'reserved'}
        transport = TRANSPORT_STOP.fullmatch(reason)
        http_code = http_transport_code(reason, lane)
        if http_code:
            events = [json.loads(line) for line in (ep / 'transport-events.jsonl').read_text().splitlines() if line]
            response_file = ep / 'model-responses.jsonl'
            responses = [json.loads(line) for line in response_file.read_text().splitlines() if line] if response_file.exists() else []
            verify_http_terminal_receipts(http_code, reserved, calls, events, responses)
        elif transport:
            events = [json.loads(line) for line in (ep / 'transport-events.jsonl').read_text().splitlines() if line]
            require(reserved and set(reserved) <= {x.get('call_id') for x in events
                    if x.get('phase') == 'network_error' and x.get('error_type') == transport[1]},
                    f'case {case.name}: ambiguous transport receipt is missing')
        else:
            require(not reserved and (ep / 'model-responses.jsonl').stat().st_size > 0,
                    f'case {case.name}: terminal model usage is not settled')
        with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True, timeout=3)) as conn:
            for call in calls.values():
                row = conn.execute('SELECT status,charge FROM calls WHERE id=?',
                                   (call['shared_id'],)).fetchone()
                require(row and row[0] == call['status']
                        and math.isclose(row[1], call['charge_cny'], abs_tol=1e-8),
                        f'case {case.name}: local and shared fees disagree')
        return {'task': case.name, 'reason': reason, 'reserved_calls': len(reserved),
                'reserved_cny': sum(r['charge_cny'] for r in reserved.values())}


def adoptable(lane, prior, task, active, allow_departed=False):
    from shared_pool import identity
    who=identity(active['pid'])
    if who is None and not allow_departed:return None
    key=f'{lane.parent.name}/{lane.name}';handover=read(STATE/'v3-handover.json')
    receipt=handover.get('retired',{}).get(key)
    require(receipt is not None,'live worker has no dispatcher handover')
    bound=next((v for v in receipt['workers'] if v and v['pid']==active['pid']),None)
    require(who is None or bound==who,'retained worker identity changed')
    who=who or bound or {'pid':active['pid'],'start':'departed','args':[]}
    case=Path(active['case']);job=read(case/'execution.json')
    require(case==lane/'cases'/prior['phase']/task['task_id'] and job['task']==task
            and job['benchmark']==lane.name and job['version']['version_id']==prior['version_id']
            and job['config_sha256']==sha(lane/'configs/without_memory.json')
            and job['executor_release'] in RELEASES and job['source_lock']==sha(Path(job['executor_release'])/'source-lock.json')
            and not job['version']['task_experiences'],'retained worker execution or Graph changed')
    require(who['start']=='departed' or (str(Path(job['executor_release'])/'batch.py') in who['args'] and '--job' in who['args']
            and who['args'][who['args'].index('--job')+1]==str(case/'execution.json')),
            'retained worker command differs from execution')
    return {'identity':who,'task':task,'case':str(case),
            'key':lane.parent.parent.name+':'+lane.parent.name+':'+lane.name+':'+prior['phase']+':'+task['task_id']}


def prepare(lane, allow_cleanup=False):
    prior = read(lane / 'progress.json')
    require(not hold(lane), 'explicit hold')
    require(prior['state'] in RESUMABLE and prior['executor_release'] in RELEASES
            and prior['benchmark'] == lane.name, 'checkpoint is outside the v2 continuation')
    require(not (lane / 'completion.json').exists(), 'final completion exists')
    arm = lane / 'arms/without_memory'
    registry = read(arm / 'train/registry/registry.json')
    require(registry['active_version_id'] == prior['version_id'], 'Graph registry moved past the checkpoint')
    updates = {f'update-{i:04}' for i in range(1, len(prior['updates']) + 1)}
    recovered_learning = False
    if lane == lane_path('B/osworld_verified'):
        from zh_b_learning_recovery import reconcile
        recovered_learning = reconcile(lane, prior, registry, updates, BUDGETS[lane.name], allow_cleanup)
    require({p.name for p in arm.glob('update-*')} == updates, 'uncommitted Graph learning step')
    tasks = {r['task_id']: r for r in read(lane / 'tasks.json')}
    phase_by_split = {'train': 'evolution', 'heldout': 'test'}
    require(prior['phase'] in phase_by_split.values(), 'unknown checkpoint phase')
    if prior['phase'] == 'test':
        frozen = read(lane / 'frozen-final-version.json')['version']
        require(frozen['version_id'] == prior['version_id'] == prior['frozen_version']
                and not frozen['task_experiences'], 'frozen Graph changed')
    cases = {p for phase in phase_by_split.values() for p in (lane / 'cases' / phase).glob('*') if p.is_dir()}

    def case_for(tid):
        require(re.fullmatch(r'[0-9a-f-]+', tid) and tid in tasks, 'unknown checkpoint task')
        return lane / 'cases' / phase_by_split[tasks[tid]['split']] / tid

    audit = CaseAudit(lane.name, allow_cleanup=allow_cleanup)
    results = list(prior['results'])
    completed = {r['task_id']: r for r in results}
    learning = list(prior['pending_learning'])
    retained = {a['task']: a for a in prior['active']}
    require(len(completed) == len(results) and len(retained) == len(prior['active'])
            and not completed.keys() & retained.keys(), 'duplicate checkpoint task')
    require({case_for(t) for t in completed.keys() | retained.keys()} == cases,
            'unindexed case directory or absent execution; reconcile before dispatch')
    for tid, result in completed.items():
        require(read(case_for(tid) / 'episode/result.json') == result, f'case {tid}: checkpoint result mismatch')
    retained_failures = []
    adopted=[]
    from shared_pool import identity
    rolling=any(identity(v['pid']) for v in retained.values())
    blocked = None if recovered_learning else prior.get('blocked')
    if blocked:
        candidates = [r for r in results if r.get('error') == blocked]
        require(terminal_reason(blocked, lane) and candidates, 'unrecognized engineering stop')
        for r in candidates:
            retained_failures.append(audit.terminal_failure(case_for(r['task_id']), r))
    for tid, active in retained.items():
        case = case_for(tid)
        require(str(case) == active['case'], f'case {tid}: invalid active path')
        live=adoptable(lane,prior,tasks[tid],active,allow_departed=rolling)
        if live:
            if not identity(active['pid']):
                terminal=read(case/'episode/result.json')
                if terminal['status']!='completed':audit.terminal_failure(case,terminal)
                else:audit.closed(case,terminal)
            adopted.append(live)
            continue
        r = read(case / 'episode/result.json')
        require(r['task_id'] == tid, f'case {tid}: wrong terminal identity')
        if r['status'] == 'completed':audit.closed(case, r)
        if r['status'] == 'completed' and isinstance(r['official_score'], (int, float)):
            if prior['phase'] == 'evolution':
                learning.append(tid)
        else:
            retained_failures.append(audit.terminal_failure(case, r))
        results.append(r)
        completed[tid] = r
    require(len(learning) == len(set(learning)) <= 4 and (prior['phase']!='evolution' or len(learning)+len(adopted)<=4), 'invalid pending learning batch')
    for tid in learning:
        r = completed[tid]
        t = read(case_for(tid) / 'episode/trajectory.json')
        require(r['status'] == 'completed' and t['task_id'] == tid and t['completed'] is True
                and t['official_score'] == r['official_score']
                and t['version_id'] == r['version_id'], f'case {tid}: invalid training trajectory')
    return dict(prior, results=results, pending_learning=learning, active=[], blocked=None, adopted_live=adopted), retained_failures


def adapt(native_source):
    """Derive only the coordinator; workers and benchmark/Graph code remain v2."""
    node = next(n for n in ast.parse(native_source).body
                if isinstance(n, ast.FunctionDef) and n.name == 'coordinator')
    source = ast.get_source_segment(native_source, node)
    changes = (
        ("p=subprocess.Popen([str(PY),'-B','-u',__file__,'episode','--job',str(case/'execution.json')]", "p=subprocess.Popen(patrol_worker_command([str(PY),'-B','-u',__file__,'episode','--job',str(case/'execution.json')])"),
        (" assert not (R/'resume-v2-launch.json').exists(),'No duplicate v2 coordinator'\n"
         " prior=read(R/'progress.json');registry=Registry(root/'train/registry',config)",
         " prior=patrol_prepare(R);registry=Registry(root/'train/registry',config)"),
        (" write(R/'resume-v2-launch.json',{'at':time.time(),'pid':os.getpid(),'protocol':'retained terminal adoption; no task replay','source_lock':sha(RELEASE/'source-lock.json'),'release':str(RELEASE)})\n"
         " evaluator=FragmentEvaluator(config,[],root/'fragment-evaluation-v2',base.Factory('without_memory'),base.NoGUI(),stop_requested=stop)",
         " evaluator=FragmentEvaluator(config,[],patrol_fragment_dir,base.Factory('without_memory'),base.NoGUI(),stop_requested=stop)"),
        (" if phase=='test':frozen=read(R/'frozen-final-version.json')['version']",
         " if phase=='test':frozen=read(R/'frozen-final-version.json')['version']\n patrol_started(R,prior)"),
        ("    else:blocked=r.get('error') or r['status']",
         "    elif not patrol_terminal_failure(R,case,r):blocked=r.get('error') or r['status']"),
        (" pending,batch,results,blocked=restore_progress(R,tasks,prior,resolved)",
         " pending,batch,results,blocked=restore_progress(R,tasks,prior,resolved)\n active.update(patrol_adopt(prior))\n pending=[t for t in pending if t['task_id'] not in {v[1]['task_id'] for v in active.values()}]"),
    )
    for old, new in changes:
        require(source.count(old) == 1, 'v2 coordinator changed')
        source = source.replace(old, new, 1)
    return compile(source, str(NATIVE) + ' (patrol continuation)', 'exec')


def child(key):
    global V2, NATIVE
    if key.startswith('B/'):
        V2 = B_RELEASE
        NATIVE = V2 / 'batch.py'
    verify_registration(key)
    lane = lane_path(key)
    require(os.environ.get('ZH_PAIR_ARM_ROOT') == str(lane.parent), 'wrong worker arm')
    spec = importlib.util.spec_from_file_location('zh_pair_v2_native', NATIVE)
    native = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = native
    spec.loader.exec_module(native)
    code = adapt(NATIVE.read_text())
    if key == 'B/osworld_verified':
        require((lane / 'tasks.json').is_file() and (lane / 'cases/evolution').is_dir(), 'missing registered lane data')
    fragment_dir = (lane / 'arms/without_memory/fragment-evaluation-v2-continuations'
                    / f'{time.time_ns()}-{os.getpid()}')

    def prepared(root):
        progress, retained = prepare(root, allow_cleanup=True)
        if retained:
            audit_event(key, 'retained_terminal_failures', cases=retained)
        return progress

    def started(root, progress):
        audit_event(key, 'coordinator_resumed', pid=os.getpid(), source_lock=sha(V2 / 'source-lock.json'),
                    version_id=progress['version_id'], completed_records=len(progress['results']),
                    from_pid=progress['pid'], phase=progress['phase'], fragment_evaluation=str(fragment_dir))

    def adopted(progress):
        from shared_adoption import ExistingWorker
        result={}
        for item in progress.get('adopted_live',[]):
            who=item['identity'];result[who['pid']]=(ExistingWorker(who),item['task'],Path(item['case']),item['key'])
        if result:audit_event(key,'adopted_paid_native_workers',pids=list(result),new_model_calls=0,new_GUI_actions=0)
        return result

    def terminal_failure(root, case, result):
        if not terminal_reason(result.get('error'), root):
            return False
        try:
            proof = CaseAudit(root.name, allow_cleanup=True).terminal_failure(case, result)
            audit_event(key, 'retained_terminal_failure', **proof)
            return True
        except FATAL_PROOF as e:
            audit_event(key, 'terminal_failure_not_reconciled', task=case.name, error_type=type(e).__name__)
            return False

    from fixture_mount_guard import prefix as browser_worker_command

    def patrol_worker_command(command):
        if key in ('A/osworld_verified', 'B/osworld_verified'):
            return _zh_frame.worker_command(command)
        if key == _zh_web.LANE:
            return _zh_web.worker_command(command)
        return browser_worker_command(command)
    namespace = vars(native)
    namespace['patrol_worker_command']=patrol_worker_command
    namespace.update(patrol_prepare=prepared, patrol_started=started, patrol_terminal_failure=terminal_failure,
                     patrol_fragment_dir=fragment_dir, patrol_adopt=adopted, stop=lambda: bool(hold(lane)))
    exec(code, namespace)
    if key == 'B/osworld_verified':
        from zh_b_learning_recovery import install
        setup = native.setup
        def setup_with_learning_recovery(benchmark):
            base = setup(benchmark)
            install(base)
            return base
        native.setup = setup_with_learning_recovery
    try:
        native.coordinator(lane.name, resume=True)
    except Exception as e:
        audit_event(key, 'continuation_error', pid=os.getpid(), error_type=type(e).__name__)
        raise


def inspect(kick):
    verify_registration()
    with (STATE / 'patrol.lock').open('a') as guard:
        try:
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {'state': 'already_inspecting'}
        from shared_pool import CAPACITY as capacities
        snapshot = process_snapshot()
        report = {}
        for key, actual in snapshot.items():
            lane = lane_path(key)
            row = report[key] = dict(actual)
            p = {}
            try:
                p = read(lane / 'progress.json')
                row.update(phase=p['phase'], valid=p['valid'], successes=p['successes'],
                           checkpoint=p['state'], remaining=p['remaining'], progress_at=p['at'])
                marker = hold(lane)
                handover=read(STATE/'v3-handover.json') if (STATE/'v3-handover.json').exists() else {}
                if key in handover.get('pending',[]):
                    row.update(state='verified_executor_handover_pending')
                elif marker:
                    row.update(state='explicit_hold', reason=str(marker))
                elif actual['coordinators'] or actual['workers']:
                    procs = actual['coordinators'] + actual['workers']
                    row.update(state=('owner_paused' if any(x['state'] in ('T','t') for x in procs)
                                      else 'live_coordinator' if actual['coordinators'] else 'workers_draining'))
                elif p['state'] == 'completed':
                    row.update(state='completed')
                elif key.startswith('B/') and not capacities[lane.name]:
                    row.update(state='benchmark_paused', reason='shared benchmark capacity is 0')
                else:
                    verify_registration(key)
                    with (lane / 'arms/without_memory/batch.lock').open('r') as owner:
                        fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        reconciled, retained = prepare(lane, allow_cleanup=kick)
                    row.update(state='ready', retained_failures=retained, adopted=len(reconciled['results']) - len(p['results']))
                    if kick:
                        require(not hold(lane), 'hold set during inspection')
                        env = dict(os.environ, ZH_PAIR_ARM_ROOT=str(lane.parent), PYTHONDONTWRITEBYTECODE='1',
                                   CUDA_VISIBLE_DEVICES='', NVIDIA_VISIBLE_DEVICES='void')
                        with (STATE / (key.replace('/', '-') + '.log')).open('ab') as log:
                            proc = subprocess.Popen([str(PY), str(LOADER), str(PY), '-B', '-u',
                                                     str(Path(__file__).resolve()), '--resume-lane', key],
                                                    cwd=lane.parent.parent, env=env, stdin=subprocess.DEVNULL,
                                                    stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                        row.update(state='continuation_dispatched', launched_pid=proc.pid)
                        audit_event(key, 'dispatched', pid=proc.pid)
            except BlockingIOError:
                row.update(state='native_lock_held')
            except FATAL_PROOF as e:
                row.update(state='repair_blocked', reason=str(e) if type(e) is ValueError else type(e).__name__)
                if isinstance(e, FileNotFoundError) and e.filename:
                    row['reason'] = 'missing checkpoint artifact: ' + Path(e.filename).name
                if 'blocked' in p:
                    row['native_reason'] = p.get('blocked')
        data = {'at': time.time(), 'lanes': report}
        if kick:
            write(STATE / 'latest.json', data)
        return data


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--kick', action='store_true')
    parser.add_argument('--resume-lane', choices=LANES)
    args = parser.parse_args()
    if args.resume_lane:
        child(args.resume_lane)
    else:
        print(json.dumps(inspect(args.kick), ensure_ascii=False))


