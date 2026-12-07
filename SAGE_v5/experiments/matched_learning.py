"""Independent or matched training with development and final confirmation.

One coordinator owns its configured worker pool. Every paid attempt has an immutable
intent; restarting reads completed attempts and never replays an unknown one.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
import fcntl
import hashlib
import importlib
import json
import math
from pathlib import Path
import subprocess
import sys
import time

import regression as runner
import selection_gate

ROOT = runner.ROOT
PLAN = json.loads((ROOT/'matched-plan.json').read_text())
TASKS = {r['id']: r['task'] for r in PLAN['tasks']}
save = runner.write


def read(path):
    return json.loads(Path(path).read_text())


def policy(arm, value):
    module = importlib.import_module('sage3' if arm == 'v4' else 'sage5')
    return module.Graph.from_dict(value) if arm == 'v4' else module.Workflow(value)


def validate_plan():
    selection_gate.validate_design(PLAN, TASKS, {'v4', 'v5'})
    for arm, value in PLAN['initial'].items():
        policy(arm, value)


def load_trial(out, arm):
    directory = ROOT/out
    result, grade = read(directory/'result.json'), read(directory/'grade.json')
    if (result.get('status') in selection_gate.ENGINEERING_FAILURES or
            result.get('unknown_usage', 0) or result.get('repair_unknown_usage', 0)):
        raise ValueError('Engineering failure or unknown model usage; inspect without replay')
    if (grade.get('status') != 'graded' or grade.get('cleaned') is not True
            or grade.get('wz7_cleanup_verified') is not True or grade.get('cleanup_errors')):
        raise ValueError('Official grade and verified cleanup required')
    if any(grade.get(k) != result.get(k) for k in ('run_id','task_id','project_tokens')):
        raise ValueError('Grade/result identity or accounting mismatch')
    if policy(arm, result['graph']).identity != result['graph_id']:
        raise ValueError('Policy identity mismatch')
    score, tokens = grade['score'], result['project_tokens']
    if type(score) not in (float,int) or not math.isfinite(score) or not 0 <= score <= 1:
        raise ValueError('Complete official score required')
    if type(tokens) is not int or tokens < 0:
        raise ValueError('Known usage required')
    if arm == 'v5':
        from sage5.evolution import Trial
        Trial.from_run(directory)
    return dict(task_id=result['task_id'],split=result['split'],policy_id=result['graph_id'],
                comparison_key=result['comparison_key'],score=score,tokens=tokens,
                episode_status=result['status'])


def episode(job):
    runner.check_stop()
    identity = hashlib.sha256(job['out'].encode()).hexdigest()
    intent = ROOT/'jobs'/(identity+'.json')
    if not intent.exists() and runner.CONFIG.get('resume_from'):
        from training_resume import reuse
        current=policy(job['arm'],job.get('workflow',job.get('graph')))
        if reuse(ROOT,job,current.identity,load_trial,save):
            save(intent,dict(job,imported_training=True))
    if not intent.exists():
        with intent.open('x') as stream:
            json.dump(job, stream, indent=2)
        with (ROOT/'logs'/(identity+'.log')).open('x') as log:
            proc = subprocess.Popen([sys.executable,'-Bu',__file__,'--one',str(intent)],
                                    stdout=log, stderr=subprocess.STDOUT)
            save(ROOT/'workers'/(identity+'.json'),dict(pid=proc.pid,out=job['out'],
                start=(Path('/proc')/str(proc.pid)/'stat').read_text().split()[21]))
            proc.wait()
    return load_trial(job['out'],job['arm'])


def batch(jobs):
    return selection_gate.bounded_batch(jobs, PLAN['task_concurrency'], episode,
        lambda state: save(ROOT/'stage-progress.json', dict(at=time.time(), **state)))


def make_job(arm, tid, current, split, out):
    return dict(task=TASKS[tid],arm=arm,split=split,out=out,
                category=arm+'.'+split,
                **{'graph' if arm=='v4' else 'workflow': current.to_dict()})


def assess(parent, child, old, new, stage='development'):
    return selection_gate.assess(parent.identity, child.identity, old, new,
        PLAN['train'] + PLAN['test'], PLAN[stage], stage)


def proposal_worker(path):
    runner.configure()
    state = read(path)
    arm = state.pop('_arm')
    images = state.pop('_images')
    module = importlib.import_module('sage3' if arm=='v4' else 'sage5')
    actor = runner.client(module,arm+'.proposal')
    try:
        from proposal_protocol import generate
        key = 'graph' if arm == 'v4' else 'workflow'
        generate(actor, state, [('Training evidence screen',Path(p).read_bytes()) for p in images],
                 module.core.object_reply, lambda value:policy(arm,value), save, path.parent, key)
    finally:
        actor.close()


def propose(arm, number, parent, paths):
    folder = ROOT/'search'/arm/f'round-{number:02d}'
    folder.mkdir(parents=True,exist_ok=True)
    intent = folder/'proposal-input.json'
    if not intent.exists():
        if arm=='v4':
            from sage3.evolution import Trial
            state = dict(graph=parent.to_dict(),
                training=[asdict(Trial.from_run(ROOT/p,read(ROOT/p/'grade.json'))) for p in paths],
                instruction=PLAN['v4_proposal_instruction'],
                _images=[str(ROOT/paths[0]/'initial.png')])
        else:
            from sage5.evolution import experience
            from sage5.strategies import strategy_schema
            state = dict(parent=parent.to_dict(),experience=[experience(ROOT/p) for p in paths],
                archive=[read(p) for p in sorted((ROOT/'search'/arm).glob('round-*/review.json'))],
                instruction=PLAN['v5_proposal_instruction'],strategy_options=strategy_schema(),_images=[])
        state['training_policy_note'] = 'Only this round training trajectories are proposal evidence. Development reviews are search feedback. Confirmation and test evidence are unavailable.'
        state['_arm'] = arm
        save(intent,state)
        with (folder/'proposal.log').open('x') as log:
            proc = subprocess.Popen([sys.executable,'-Bu',__file__,'--propose',str(intent)],
                                    stdout=log,stderr=subprocess.STDOUT)
            proc.wait()
    if not (folder/'proposal.json').exists() and (folder/'proposal-error.json').exists():
        raise ValueError(read(folder/'proposal-error.json')['detail'])
    value = read(folder/'proposal.json')
    return policy(arm,value['graph' if arm=='v4' else 'workflow'])


def proposal_failure(arm, number, error):
    failure = ROOT/'search'/arm/f'round-{number:02d}'/'proposal-error.json'
    if failure.exists():
        record = read(failure)
        return dict(approved=False, reason='invalid_candidate' if record['usage_known'] else 'proposal_engineering_failure',
                    detail=record['detail'], usage_known=record['usage_known'])
    try:
        reply = read(ROOT/'search'/arm/f'round-{number:02d}'/'proposal-reply.json')
        known = all(type(reply.get(k)) is int and reply[k] >= 0
                    for k in ('input_tokens', 'output_tokens'))
    except (OSError, ValueError):
        known = False
    return dict(approved=False, reason='invalid_candidate' if known else 'proposal_engineering_failure',
                detail=str(error), usage_known=known)


def alive(receipt):
    p = Path('/proc')/str(receipt['pid'])/'stat'
    try:
        fields = p.read_text().split()
        return fields[21]==receipt['start'] and fields[2]!='Z'
    except FileNotFoundError:
        return False


def wait_predecessor():
    if not PLAN.get('wait_for'):
        return
    root = Path(PLAN['wait_for'])
    while True:
        runner.check_stop()
        if not alive(read(root/'LAUNCHED.json')):
            if read(root/'status.json').get('state')!='finished':
                raise RuntimeError('Predecessor incomplete; inspect without replay')
            if any(alive(read(p)) for p in (root/'workers').glob('*.json')):
                raise RuntimeError('Predecessor still owns workers')
            return
        save(ROOT/'status.json',dict(state='waiting_for_regression',at=time.time(),predecessor=str(root)))
        time.sleep(10)


def coverage():
    rows = {}
    for arm in PLAN['initial']:
        valid, failed, attempted = [], {}, []
        for p in sorted((ROOT/'learning'/arm).glob('round-*/train/*')):
            attempted.append(p.name)
            try:
                load_trial(str(p.relative_to(ROOT)),arm);valid.append(p.name)
            except Exception as exc:
                failed[p.name] = str(exc)
        rows[arm] = dict(planned=len(PLAN['train']),attempted=len(set(attempted)),valid=len(set(valid)),
                         failed=failed,not_started=sorted(set(PLAN['train'])-set(attempted)))
    save(ROOT/'training-coverage.json',rows)
    return rows


def seal_plan():
    """Resuming must not change data splits, candidates, or acceptance margins."""
    seal = dict(plan_sha256=hashlib.sha256(json.dumps(PLAN, sort_keys=True).encode()).hexdigest(),
                rule=selection_gate.RULE)
    path = ROOT/'selection-protocol.json'
    if path.exists():
        if read(path) != seal:
            raise ValueError('Selection protocol changed; use a new independent experiment')
    else:
        save(path, seal)


def confirm(parents):
    """Use the untouched confirmation set once, then publish or fall back."""
    folder = ROOT/'confirmation'
    folder.mkdir(exist_ok=True)
    initial = {a: policy(a, p) for a, p in PLAN['initial'].items()}
    intent = dict(candidates={a:p.to_dict() for a,p in parents.items()},
                  initial=PLAN['initial'], task_ids=PLAN['confirmation'], rule=selection_gate.RULE)
    if (folder/'intent.json').exists():
        if read(folder/'intent.json') != intent:
            raise ValueError('Confirmation has already been consumed by another candidate')
    else:
        save(folder/'intent.json', intent)
    if (folder/'review.json').exists():
        return {a:policy(a,p) for a,p in read(folder/'review.json')['published'].items()}
    jobs = []
    for i, tid in enumerate(PLAN['confirmation']):
        for arm, candidate in parents.items():
            if candidate.identity == initial[arm].identity:
                continue
            pair = [('initial', initial[arm]), ('candidate', candidate)]
            if i % 2:
                pair.reverse()
            jobs.extend(make_job(arm, tid, p, 'validation', f'confirmation/{arm}/{label}/{tid}')
                        for label, p in pair)
    save(ROOT/'status.json', dict(state='final_confirmation', at=time.time()))
    rows, errors = batch(jobs)
    save(folder/'trials.json', dict(valid=rows, errors=errors))
    if errors:
        save(ROOT/'status.json', dict(state='engineering_hold', phase='confirmation',
             at=time.time(), errors=errors))
        return None
    published, reviews = {}, {}
    for arm, candidate in parents.items():
        if candidate.identity == initial[arm].identity:
            review = dict(approved=False, reason='unchanged_candidate', stage='confirmation',
                          parent_id=initial[arm].identity, candidate_id=candidate.identity,
                          rule=selection_gate.RULE)
        else:
            prefix = f'confirmation/{arm}/'
            old = [r for k,r in rows.items() if k.startswith(prefix+'initial/')]
            new = [r for k,r in rows.items() if k.startswith(prefix+'candidate/')]
            review = assess(initial[arm], candidate, old, new, 'confirmation')
        published[arm] = candidate if review['approved'] else initial[arm]
        reviews[arm] = dict(review, published_id=published[arm].identity,
                            fallback='initial_policy')
    save(folder/'review.json', dict(arms=reviews, published={a:p.to_dict() for a,p in published.items()},
                                   at=time.time()))
    return published


def main():
    runner.configure();validate_plan()
    with (ROOT/'learning.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        seal_plan()
        wait_predecessor()
        parents = {arm:policy(arm,value) for arm,value in PLAN['initial'].items()}
        for number, spec in enumerate(PLAN['rounds']):
            runner.check_stop()
            stage = ROOT/'rounds'/f'{number:02d}'
            stage.mkdir(parents=True,exist_ok=True)
            if (stage/'selected.json').exists():
                parents = {a:policy(a,v) for a,v in read(stage/'selected.json').items()}
                continue
            budget = read(runner.BASE/'budget-state.json')
            maximum = read(runner.BASE/'plan.json')['max_total_tokens']
            if not runner.budget_limits_disabled() and maximum-budget['spent']-budget['reserved']<PLAN['round_admission_tokens']:
                save(ROOT/'status.json',dict(state='budget_wait',round=number,at=time.time(),
                    available=maximum-budget['spent']-budget['reserved']))
                coverage();return
            save(ROOT/'status.json',dict(state='paired_training',round=number,at=time.time()))
            arms = list(parents)
            if number % 2:
                arms.reverse()
            jobs = [make_job(a,t,parents[a],'train',f'learning/{a}/round-{number:02d}/train/{t}')
                    for t in spec['train'] for a in arms]
            valid, errors = batch(jobs)
            save(stage/'training.json',dict(valid=valid,errors=errors));coverage()
            if errors:
                save(ROOT/'status.json', dict(state='engineering_hold', phase='train', round=number,
                                             at=time.time(), errors=errors))
                return
            # Both proposal generators consume exactly the same successfully graded task IDs.
            common = [t for t in spec['train'] if all(
                f'learning/{a}/round-{number:02d}/train/{t}' in valid for a in parents)]
            save(stage/'common-training.json',dict(task_ids=common,excluded=sorted(set(spec['train'])-set(common))))
            children, reviews = {}, {}
            if len(common)<min(PLAN['minimum_common_training'],len(spec['train'])):
                reviews = {a:dict(approved=False,reason='insufficient_common_training',count=len(common)) for a in parents}
            else:
                with ThreadPoolExecutor(max_workers=len(parents)) as pool:
                    pending = {pool.submit(propose,a,number,p,
                        [f'learning/{a}/round-{number:02d}/train/{t}' for t in common]):a for a,p in parents.items()}
                    for future in as_completed(pending):
                        arm = pending[future]
                        try:
                            candidate = future.result()
                            if candidate.identity==parents[arm].identity:
                                reviews[arm] = dict(approved=False,reason='unchanged_candidate')
                            else:
                                children[arm] = candidate
                        except Exception as exc:
                            reviews[arm] = proposal_failure(arm, number, exc)
            if any(r['reason'] == 'proposal_engineering_failure' for r in reviews.values()):
                save(stage/'proposals.json', reviews)
                save(ROOT/'status.json', dict(state='engineering_hold', phase='proposal',
                                             round=number, at=time.time(), errors=reviews))
                return
            validation = []
            for i,t in enumerate(spec['validation']):
                for arm,child in children.items():
                    pair = [('parent',parents[arm]),('candidate',child)]
                    if (i+number)%2:pair.reverse()
                    validation.extend(make_job(arm,t,p,'validation',
                        f'learning/{arm}/round-{number:02d}/{label}/{t}') for label,p in pair)
            if validation:
                save(ROOT/'status.json',dict(state='paired_validation',round=number,at=time.time()))
                rows, failures = batch(validation)
                if failures:
                    save(stage/'validation.json', dict(valid=rows, errors=failures))
                    save(ROOT/'status.json', dict(state='engineering_hold', phase='development',
                         round=number, at=time.time(), errors=failures))
                    return
                for arm,child in children.items():
                    prefix = f'learning/{arm}/round-{number:02d}/'
                    failures_arm = {k:v for k,v in failures.items() if k.startswith(prefix)}
                    if failures_arm:
                        reviews[arm] = dict(approved=False,reason='incomplete_validation',errors=failures_arm)
                    else:
                        old = [v for k,v in rows.items() if k.startswith(prefix+'parent/')]
                        new = [v for k,v in rows.items() if k.startswith(prefix+'candidate/')]
                        reviews[arm] = assess(parents[arm],child,old,new)
                        if reviews[arm]['approved']:parents[arm] = child
            for arm,review in reviews.items():
                folder=ROOT/'search'/arm/f'round-{number:02d}';folder.mkdir(parents=True,exist_ok=True)
                save(folder/'review.json',review)
            save(stage/'selected.json',{a:p.to_dict() for a,p in parents.items()})
        counts=coverage()
        if any(v['valid']!=len(PLAN['train']) for v in counts.values()):
            save(ROOT/'status.json',dict(state='training_incomplete',at=time.time(),coverage=counts));return
        parents = confirm(parents)
        if parents is None:
            return
        save(ROOT/'frozen-policies.json',dict(policies={a:p.to_dict() for a,p in parents.items()},
             coverage=counts,confirmation='confirmation/review.json',rule=selection_gate.RULE,at=time.time()))
        save(ROOT/'status.json',dict(state='frozen_test',at=time.time()))
        jobs = [make_job(a,t,parents[a],'test',f'test/{a}/{t}/attempt-001') for t in PLAN['test'] for a in parents]
        rows,errors = batch(jobs)
        summary = {}
        for arm in parents:
            values=[v for k,v in rows.items() if k.startswith('test/'+arm+'/')]
            summary[arm]=dict(valid=len(values),expected=len(PLAN['test']),full_successes=sum(v['score']==1 for v in values),
                              score_sum=sum(v['score'] for v in values),project_tokens=sum(v['tokens'] for v in values))
        save(ROOT/'test-summary.json',dict(arms=summary,errors=errors))
        save(ROOT/'status.json',dict(state='engineering_hold' if errors else 'finished', phase='test',
                                    at=time.time(),summary=summary,errors=errors))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--one',type=Path);parser.add_argument('--propose',type=Path)
    parser.add_argument('--check',action='store_true');args=parser.parse_args()
    if args.one:runner.one_job(read(args.one))
    elif args.propose:proposal_worker(args.propose)
    elif args.check:
        runner.configure();validate_plan();print(f"{len(PLAN['train'])} training tasks, 18 development + 18 final confirmation, native policies and disjoint tests verified")
    else:
        try:main()
        except Exception as exc:
            save(ROOT/'status.json',dict(state='blocked',at=time.time(),error=type(exc).__name__,detail=str(exc)))
            raise
