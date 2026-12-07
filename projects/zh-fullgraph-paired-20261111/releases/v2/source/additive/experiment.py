"""Explicit, injected training/evaluation entry points. There is no live CLI.

Callers own environment provisioning and the common monetary ledger. Importing,
preparing configurations or running offline tests cannot launch an experiment.
"""
import copy
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .config import validate_config
from .evolution import Registry, LearningFunction, LearningStopped
from .graph import initial_graph, starting_graph
from .manifest import check_task, freeze_tasks
from .runner import run_episode
from .replay import reusable_result


def _guard(component, config):
    if type(getattr(component, 'live', None)) is not bool:
        raise ValueError('factories/evaluator must explicitly declare live: bool')
    if component.live and not config['allow_live']:
        raise ValueError('live experiment disabled')


def _write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def _close(env):
    close = getattr(env, 'close', None)
    if close is not None:close()


def _episode_waves(tasks, offset, out, config, clients, environments, version,
                   stop, boundary, width, remaining, report, runner, replay_manifest=None):
    """Join each bounded wave before ordered commits or a learning checkpoint."""
    index = offset
    while index < len(tasks):
        if stop():
            report['status'] = 'paused'; return
        if boundary():
            report['status'] = 'handover_ready'; return
        count = min(width, remaining(), len(tasks)-index)
        jobs = []
        cached = {}
        frozen = copy.deepcopy(version())
        for pos in range(index, index+count):
            case = out / ('task-%04d' % (pos+1))
            if case.exists():
                result = reusable_result(replay_manifest, case, tasks[pos], config, frozen)
                if result is not None:
                    cached[pos+1] = result
                elif case.exists():
                    raise ValueError('unreconciled task directory; refusing replay')
            jobs.append((pos+1, tasks[pos], case))
        # Live callers supply a subprocess runner: DesktopEnv and metered
        # clients belong to one episode process, never a shared GUI thread.
        pending_jobs = [job for job in jobs if job[0] not in cached]
        if len(pending_jobs) == 1:
            pos,task,case = pending_jobs[0]
            cached[pos] = runner(config, clients, environments, task, case,
                                'heldout' if task['split']=='heldout' else 'episode',
                                copy.deepcopy(frozen), stop)
        elif pending_jobs:
            with ThreadPoolExecutor(max_workers=len(pending_jobs)) as pool:
                pending = [pool.submit(runner, config, clients, environments, task, case,
                                       'heldout' if task['split']=='heldout' else 'episode',
                                       copy.deepcopy(frozen), stop) for _,task,case in pending_jobs]
                for (pos,_,_), future in zip(pending_jobs, pending):
                    cached[pos] = future.result()
        for pos,task,_ in jobs:
            yield pos,task,cached[pos]
        index += count


def _run_owned(config, client_factory, env_factory, task, case, purpose, version, stop_requested):
    client = client_factory(case / 'model', purpose)
    try:
        try:
            env = env_factory(copy.deepcopy(task))
        except Exception as error:
            # Provisioning can fail before run_episode creates its evidence.
            case.mkdir(parents=True, exist_ok=True)
            result = {'task_id':task['task_id'],'arm':config['arm'],'split':task['split'],
                      'status':'paused' if stop_requested() else 'engineering_failure',
                      'official_score':None,'actions':0,'requests':0,
                      'actual_requests':getattr(client,'actual_requests',0),
                      'cost':getattr(client,'cost',None),'version_id':version['version_id'],
                      'error':type(error).__name__+': '+str(error)[:500]}
            _write(case/'provisioning-result.json',result)
            return result
        try:
            return run_episode(config, client, env, task, case / 'episode',
                               version=version, stop_requested=stop_requested)
        finally:
            _close(env)
    finally:
        _close(client)


class EpisodeEvaluator:
    """Execute a declared validation task on a fresh environment for each version.

    client_factory(directory, purpose) returns a fresh, metered client;
    env_factory(task) returns an owned environment and may implement close().
    Both factories declare live:bool before they may be invoked.
    """
    def __init__(self, config, tasks, directory, client_factory, env_factory,
                 *, stop_requested=lambda:False, episode_runner=None):
        self.config = validate_config(config)
        for factory in (client_factory, env_factory):_guard(factory, self.config)
        self.live = client_factory.live or env_factory.live
        if client_factory.live != env_factory.live:
            raise ValueError('evaluation model and environment must share the same execution mode')
        self.tasks = {t['task_id']: copy.deepcopy(t) for t in tasks}
        if len(self.tasks) != len(tasks):raise ValueError('duplicate evaluation task IDs')
        for declared in self.config['validation_tasks']:
            actual = self.tasks.get(declared['task_id'])
            if actual is None or actual['split'] != declared['split']:
                raise ValueError('validation task does not match the frozen manifest')
            check_task(self.config, actual)
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=False)
        self.client_factory, self.env_factory = client_factory, env_factory
        self.stop_requested = stop_requested
        self.counter = 0
        self.episode_runner = episode_runner or _run_owned

    def __call__(self, spec, version):
        if spec not in self.config['validation_tasks']:
            raise ValueError('task not declared for publication validation')
        if self.stop_requested():raise RuntimeError('user_stop')
        task = copy.deepcopy(self.tasks[spec['task_id']])
        self.counter += 1
        case = self.directory / ('case-%05d' % self.counter)
        result = self.episode_runner(self.config, self.client_factory, self.env_factory, task, case,
                            'evaluation', version, self.stop_requested)
        return {'task_id':task['task_id'], 'version_id':version['version_id'],
                'completed':result['status'] not in ('engineering_failure','paused'),
                'engineering_error':result['status']=='engineering_failure',
                'score':result['official_score'], 'cost':result['cost'],
                'evidence_directory':str(case),
                'actual_requests':result.get('actual_requests'), 'actions':result.get('actions'),
                'environment_clean':result.get('environment_clean') is True,
                'retry_safe_zero_start':result.get('retry_safe_zero_start') is True}


def run_training_stream(config, tasks, directory, client_factory, env_factory,
                        *, evaluator=None, learning_every=4, stop_requested=lambda:False,
                        resume=False, stop_at_boundary=lambda:False, concurrency=1,
                        episode_runner=None, replay_manifest=None):
    """One arm, new output directory, task-boundary publication and inheritance.

    No implicit resume/replay: existing output raises. Other arms own separate
    streams/registries. Heldout tasks never enter this function. Fixed arms make
    zero post-task learning calls. A checkpoint failure is retained in updates;
    its old active version remains usable by subsequent tasks.
    """
    config = validate_config(config)
    if config['graph'] != starting_graph(config):
        raise ValueError('new streams must begin with the common initial graph')
    for factory in (client_factory, env_factory):_guard(factory, config)
    if evaluator is not None:_guard(evaluator, config)
    if evaluator is not None and getattr(evaluator, 'config', config) != config:
        raise ValueError('evaluator configuration must match the training stream')
    evaluation_tasks = list(evaluator.tasks.values()) if isinstance(evaluator, EpisodeEvaluator) else []
    freeze_tasks([*tasks, *(task for task in evaluation_tasks if task['split'] in ('development', 'validation'))])
    for task in tasks:
        check_task(config, task)
    if type(learning_every) is not int or learning_every < 1:
        raise ValueError('positive learning interval required')
    if type(concurrency) is not int or not 1 <= concurrency <= 6:
        raise ValueError('one to six episode workers per arm required')
    if concurrency > 1 and config['allow_live'] and episode_runner is None:
        raise ValueError('parallel live episodes require isolated subprocess runner')
    learn_enabled = config['features']['task_memory'] or config['features']['workflow_evolution']
    if config['allow_live'] and learn_enabled and not isinstance(evaluator, EpisodeEvaluator):
        raise ValueError('live learning requires the paired episode evaluator')
    ids = [t['task_id'] for t in tasks]
    frozen_train = [row['task_id'] for row in config['task_manifest'] if row['split'] == 'train']
    if config['task_manifest'] and ids != frozen_train:
        raise ValueError('training tasks must follow the frozen manifest order')
    excluded = {t['task_id'] for t in config['validation_tasks']}
    if len(set(ids)) != len(ids) or excluded.intersection(ids) or any(t.get('split')!='train' for t in tasks):
        raise ValueError('training stream requires unique train tasks disjoint from validation')
    if stop_requested():raise RuntimeError('user_stop')
    out = Path(directory)
    if replay_manifest is not None:
        if resume or replay_manifest.get('schema_version') != 1:
            raise ValueError('explicit replay reconciliation required; cannot combine with resume')
        if not set(replay_manifest.get('retained', {})) <= set(ids):
            raise ValueError('replay retained IDs differ from frozen training tasks')
        if (out/'registry/registry.json').exists():
            raise ValueError('replay must archive the old derived registry before rebuilding')
    out.mkdir(parents=True, exist_ok=resume or replay_manifest is not None)
    registry = Registry(out / 'registry', config)
    report = {'arm':config['arm'], 'status':'running', 'results':[], 'updates':[],
              'learning_every':learning_every,
              'task_manifest_sha256':hashlib.sha256(json.dumps(tasks,sort_keys=True).encode()).hexdigest()}
    batch = []
    if resume:
        if json.loads((out/'config.json').read_text()) != config or json.loads((out/'tasks.json').read_text()) != tasks:
            raise ValueError('resume configuration or frozen task order changed')
        report = json.loads((out/'status.json').read_text())
        if report['arm'] != config['arm'] or report['learning_every'] != learning_every:
            raise ValueError('resume arm or learning interval changed')
        if len(report['results']) > len(tasks):raise ValueError('resume has excess results')
        consumed = set(registry._read()['training_trajectories'])
        for index, row in enumerate(report['results'], 1):
            if row['task_id'] != tasks[index-1]['task_id'] or row['arm'] != config['arm']:
                raise ValueError('resume result order/identity changed')
            case = out / ('task-%04d' % index)
            saved = case/'episode/result.json'
            if not saved.exists():saved=case/'provisioning-result.json'
            original = json.loads(saved.read_text())
            if any(original.get(k)!=v for k,v in row.items() if k not in ('skip_kind','runtime_source')):
                raise ValueError('resume result differs from original evidence')
            if row['status']=='paused':raise ValueError('interrupted task requires explicit reconciliation')
            if learn_enabled and row['status']!='engineering_failure' and row['task_id'] not in consumed:
                trace=json.loads((case/'episode/trajectory.json').read_text())
                if not trace['completed'] or trace['task_id']!=row['task_id']:
                    raise ValueError('resume training trace incomplete')
                batch.append(trace)
        if len(batch)>=learning_every:
            raise ValueError('pending learning checkpoint requires explicit reconciliation')
        report['status']='running'
    else:
        _write(out/'config.json', config)
        _write(out/'tasks.json', tasks)
    _write(out/'status.json', report)
    offset=len(report['results'])
    waves = _episode_waves(tasks, offset, out, config, client_factory, env_factory,
                registry.current, stop_requested, stop_at_boundary, concurrency,
                lambda: learning_every-len(batch) if learn_enabled else concurrency,
                report, episode_runner or _run_owned, replay_manifest)
    for index, task, result in waves:
        case = out / ('task-%04d' % index)
        report['results'].append(result)
        _write(out/'status.json', report)
        if result['status'] == 'paused':
            report['status'] = 'paused'
            break
        if result['status'] == 'engineering_failure':
            result['skip_kind'] = 'budget_skip' if 'budget' in str(result.get('error')).lower() else 'engineering_skip'
            _write(out/'status.json', report)
            # Shared ledger exhaustion needs operator expansion, never burn the
            # remaining frozen tasks as individual budget skips.
            if 'Shared' in str(result.get('error')):
                report['status']='blocked_shared_budget'
                break
            continue
        if learn_enabled:
            batch.append(json.loads((case/'episode/trajectory.json').read_text(encoding='utf-8')))
        if learn_enabled and len(batch)==learning_every and not stop_requested():
            update_dir = out / ('update-%04d' % index)
            update_dir.mkdir()
            client = client_factory(update_dir/'model', 'learning')
            learner = LearningFunction(config, registry, client, stop_requested=stop_requested)
            try:update = learner.learn(batch)
            except LearningStopped:
                report['status']='paused';break
            finally:_close(client)
            batch = []
            update['evaluations'] = []
            if evaluator is not None:
                # Workflow-first validation; both proposals already used the same
                # frozen parent, and a later sibling publication still requires rebase.
                candidate_ids = [update['lanes'][key]['candidate_id']
                    for key in ('workflow', 'task')
                    if update['lanes'].get(key, {}).get('candidate_id')]
                candidate_ids.extend(candidate_id for candidate_id in learner.pending_evaluations()
                                     if candidate_id not in candidate_ids)
                for candidate_id in candidate_ids:
                    if stop_requested():break
                    try:verdict = learner.evaluate(candidate_id, evaluator)
                    except LearningStopped:
                        report['status']='paused';break
                    if verdict['status']=='stale_parent':
                        rebased = learner.rebase(candidate_id)
                        if (rebased.get('status')=='proposed'
                                and rebased.get('candidate_id')!=candidate_id):
                            try:verdict = learner.evaluate(rebased['candidate_id'], evaluator)
                            except LearningStopped:
                                report['status']='paused';break
                        else:verdict = rebased
                    update['evaluations'].append(verdict)
            else:update['validation_status']='pending_explicit_evaluator'
            report['updates'].append(update)
            _write(update_dir/'summary.json',update)
            _write(out/'status.json',report)
    else:
        if report['status']=='running':report['status']='completed'
    if stop_requested():report['status']='paused'
    report['active_version_id']=registry.current()['version_id']
    report['pending_training_task_ids']=[t['task_id'] for t in batch]
    _write(out/'status.json',report)
    return report


def run_heldout(config, tasks, directory, client_factory, env_factory, *, registry, version=None, training_task_ids=(),
                stop_requested=lambda:False, concurrency=1, episode_runner=None, replay_manifest=None):
    """Evaluate one frozen snapshot without creating a learner or updating memory."""
    config = validate_config(config)
    if type(concurrency) is not int or not 1 <= concurrency <= 6:
        raise ValueError('one to six episode workers per arm required')
    if concurrency > 1 and config['allow_live'] and episode_runner is None:
        raise ValueError('parallel live episodes require isolated subprocess runner')
    if validate_config(registry.config) != config:
        raise ValueError('heldout registry belongs to a different configuration')
    active = registry.current()
    if version is not None and version != active:
        raise ValueError('heldout requires the currently published registry version')
    version = active
    freeze_tasks(tasks)
    for task in tasks:
        check_task(config, task)
    for factory in (client_factory,env_factory):_guard(factory,config)
    ids=[t['task_id'] for t in tasks]
    frozen_heldout = [row['task_id'] for row in config['task_manifest'] if row['split'] == 'heldout']
    if config['task_manifest'] and ids != frozen_heldout:
        raise ValueError('heldout tasks must follow the frozen manifest order')
    excluded=(set(training_task_ids) | set(version.get('training_task_ids',[]))
              | {t['task_id'] for t in config['validation_tasks']})
    if (len(set(ids))!=len(ids) or excluded.intersection(ids)
            or any(t.get('split')!='heldout' for t in tasks)):
        raise ValueError('heldout tasks must be unique and unseen')
    if stop_requested():raise RuntimeError('user_stop')
    frozen=copy.deepcopy(version)
    out=Path(directory)
    if replay_manifest is not None and (replay_manifest.get('schema_version') != 1
            or not set(replay_manifest.get('retained', {})) <= set(ids)):
        raise ValueError('invalid heldout replay reconciliation')
    out.mkdir(parents=True,exist_ok=replay_manifest is not None)
    results=[]
    for index,task,result in _episode_waves(tasks,0,out,config,client_factory,env_factory,
                  lambda:frozen,stop_requested,lambda:False,concurrency,lambda:concurrency,
                  {},episode_runner or _run_owned,replay_manifest):
        results.append(result)
        _write(out/'results.json',results)
        if results[-1]['status']=='paused':break
        if results[-1]['status']=='engineering_failure':
            results[-1]['skip_kind']='budget_skip' if 'budget' in str(results[-1].get('error')).lower() else 'engineering_skip'
            if 'Shared' in str(results[-1].get('error')):break
    _write(out/'results.json',results)
    return results
