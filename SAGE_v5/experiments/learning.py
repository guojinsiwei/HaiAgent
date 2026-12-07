"""Checkpointed multi-round workflow learning followed by frozen historical tests."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
import fcntl
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

import regression as runner
from sage5 import Workflow, default_workflow
from sage5.core import object_reply
from sage5.evolution import Trial, assess, experience

ROOT = runner.ROOT
PLAN = json.loads((ROOT/'learning-plan.json').read_text())
TASKS = {r['uuid']: r['task'] for r in PLAN['tasks']}


def save(path, value):
    runner.write(path,value)


def read(path):
    return json.loads(Path(path).read_text())


def validate_plan():
    groups=[set(PLAN[k]) for k in ('train','validation','test')]
    if any(not g for g in groups) or any(a & b for i,a in enumerate(groups) for b in groups[i+1:]):
        raise ValueError('Learning, selection and test must remain disjoint')
    if not set.union(*groups)<=TASKS.keys():
        raise ValueError('Unknown task ID')
    owners={}
    for row in PLAN['tasks']:
        for label,group in zip(('train','validation','test'),groups):
            if row['uuid'] in group:
                previous=owners.setdefault(row['group'],label)
                if previous!=label:raise ValueError('Asset group crosses split')
    for row in PLAN['rounds']:
        if not set(row['train'])<=groups[0] or not set(row['validation'])<=groups[1]:
            raise ValueError('Round crosses frozen split')
    if len(PLAN['test'])!=66:raise ValueError('Expected 66 common previously graded tasks')


def submit_episode(job):
    """Never replay a prior attempt, including an unknown paid request."""
    runner.check_stop()
    destination=ROOT/job['out']
    identity=hashlib.sha256(job['out'].encode()).hexdigest()
    intent=ROOT/'jobs'/(identity+'.json')
    if not intent.exists():
        with intent.open('x') as stream:json.dump(job,stream,indent=2)
        with (ROOT/'logs'/(identity+'.log')).open('x') as log:
            proc=subprocess.Popen([sys.executable,'-Bu',__file__,'--one',str(intent)],stdout=log,stderr=subprocess.STDOUT)
            save(ROOT/'workers'/(identity+'.json'),dict(pid=proc.pid,out=job['out'],
                start=(Path('/proc')/str(proc.pid)/'stat').read_text().split()[21]))
            proc.wait()
    return Trial.from_run(destination)


def batch(jobs):
    rows={};errors={}
    with ThreadPoolExecutor(max_workers=15) as pool:
        futures={pool.submit(submit_episode,job):job for job in jobs}
        for future in as_completed(futures):
            job=futures[future]
            try:rows[job['out']]=future.result()
            except Exception as exc:errors[job['out']]=str(exc)
            save(ROOT/'stage-progress.json',dict(at=time.time(),finished=len(rows)+len(errors),
                 expected=len(jobs),valid=len(rows),errors=errors))
    return rows,errors


def job(tid,policy,split,out):
    return dict(task=TASKS[tid],arm='v5',workflow=policy.to_dict(),split=split,out=out,
                category='learning.'+split if split!='test' else 'frozen-test')


def propose_worker(input_path):
    runner.configure()
    import sage5
    actor=runner.client(sage5,'learning.proposal')
    state=read(input_path)
    try:
        reply=actor.complete('evolution',state,[])
        save(input_path.with_name('proposal-reply.json'),asdict(reply))
        if reply.finish!='stop' or reply.input_tokens is None or reply.output_tokens is None:
            raise ValueError('Incomplete proposal response')
        value=object_reply(reply.text)
        if set(value)!={'workflow','hypothesis'} or not isinstance(value['hypothesis'],str) or not value['hypothesis'].strip():
            raise ValueError('Candidate requires workflow and mechanism hypothesis')
        Workflow(value['workflow'])
        save(input_path.with_name('proposal.json'),value)
    finally:actor.close()


def budget_available():
    state=read(runner.BASE/'budget-state.json')
    maximum=read(runner.BASE/'plan.json')['max_total_tokens']
    return maximum-state['spent']-state['reserved']


def wait_predecessor():
    previous=Path(PLAN['wait_for'])
    while True:
        runner.check_stop()
        launch=read(previous/'LAUNCHED.json')
        proc=Path('/proc')/str(launch['pid'])
        alive=proc.exists() and (proc/'stat').read_text().split()[21]==launch['start'] and (proc/'stat').read_text().split()[2]!='Z'
        if not alive:
            if read(previous/'status.json').get('state')!='finished':
                raise RuntimeError('Predecessor stopped incompletely; inspect before starting learning')
            for p in (previous/'workers').glob('*.json'):
                worker=read(p);q=Path('/proc')/str(worker['pid'])
                if q.exists() and (q/'stat').read_text().split()[21]==worker['start'] and (q/'stat').read_text().split()[2]!='Z':
                    raise RuntimeError('Predecessor still owns a worker')
            return
        save(ROOT/'status.json',dict(state='waiting_for_regression',at=time.time(),predecessor=str(previous)))
        time.sleep(10)


def main():
    runner.configure();validate_plan()
    with (ROOT/'learning.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        wait_predecessor()
        parent=default_workflow();completed=[]
        for number,round_spec in enumerate(PLAN['rounds']):
            runner.check_stop()
            folder=ROOT/'search'/f'round-{number:02d}';folder.mkdir(parents=True,exist_ok=True)
            selected=folder/'selected.json'
            if selected.exists():
                parent=Workflow.load(selected);completed.append(number);continue
            if budget_available()<PLAN['test_reserve_tokens']+PLAN['round_admission_tokens']:
                save(folder/'BUDGET-DEFERRED.json',dict(available=budget_available(),test_reserve=PLAN['test_reserve_tokens']))
                break
            save(ROOT/'status.json',dict(state='learning_train',round=number,at=time.time(),policy_id=parent.identity))
            train_jobs=[job(t,parent,'train',f'learning/round-{number:02d}/train/{t}') for t in round_spec['train']]
            valid,errors=batch(train_jobs)
            evidence=[experience(ROOT/p) for p in valid]
            save(folder/'training.json',dict(valid=list(valid),errors=errors))
            review=None
            if len(evidence)<4:
                review=dict(approved=False,reason='fewer_than_four_valid_training_tasks')
            else:
                intent=folder/'proposal-input.json'
                if not intent.exists():
                    state=dict(parent=parent.to_dict(),experience=evidence,
                        archive=[read(p) for p in sorted((ROOT/'search').glob('round-*/review.json'))],
                        instruction=PLAN['proposal_instruction'])
                    save(intent,state)
                    with (folder/'proposal.log').open('x') as log:
                        proc=subprocess.Popen([sys.executable,'-Bu',__file__,'--propose',str(intent)],stdout=log,stderr=subprocess.STDOUT)
                        proc.wait()
                if not (folder/'proposal.json').exists():
                    review=dict(approved=False,reason='proposal_failed_or_unknown; original request retained')
                else:
                    proposal=read(folder/'proposal.json');child=Workflow(proposal['workflow'])
                    if child.identity==parent.identity:
                        review=dict(approved=False,reason='unchanged_candidate')
                    else:
                        save(ROOT/'status.json',dict(state='paired_validation',round=number,at=time.time()))
                        validation=[]
                        for i,t in enumerate(round_spec['validation']):
                            order=[('parent',parent),('candidate',child)]
                            if i%2:order.reverse()
                            validation.extend(job(t,p,'validation',f'learning/round-{number:02d}/{label}/{t}') for label,p in order)
                        rows,failures=batch(validation)
                        if failures:
                            review=dict(approved=False,reason='incomplete_paired_validation',errors=failures)
                        else:
                            old=[rows[j['out']] for j in validation if '/parent/' in j['out']]
                            new=[rows[j['out']] for j in validation if '/candidate/' in j['out']]
                            review=assess(parent,child,old,new,round_spec['train'])
                            if review['approved']:parent=child
            save(folder/'review.json',review)
            save(selected,dict(workflow=parent.to_dict(),round=number))
            completed.append(number)
        runner.check_stop()
        accepted=[i for i in completed if read(ROOT/'search'/f'round-{i:02d}'/'review.json').get('approved')]
        save(ROOT/'frozen-workflow.json',dict(workflow=parent.to_dict(),completed_rounds=completed,
             accepted_rounds=accepted,changed_from_initial=parent.identity!=default_workflow().identity,
             planned_rounds=len(PLAN['rounds']),policy_id=parent.identity,at=time.time()))
        save(ROOT/'status.json',dict(state='frozen_test',at=time.time(),completed_rounds=completed))
        rows,errors=batch([job(t,parent,'test',f'test/{t}/attempt-001') for t in PLAN['test']])
        save(ROOT/'test-summary.json',dict(valid=len(rows),expected=len(PLAN['test']),
             full_successes=sum(t.score==1 for t in rows.values()),score_sum=sum(t.score for t in rows.values()),
             project_tokens=sum(t.tokens for t in rows.values()),errors=errors,policy_id=parent.identity))
        save(ROOT/'status.json',dict(state='finished',at=time.time(),valid=len(rows),expected=len(PLAN['test']),errors=errors))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--one',type=Path);parser.add_argument('--propose',type=Path);parser.add_argument('--check',action='store_true');args=parser.parse_args()
    if args.one:runner.one_job(read(args.one))
    elif args.propose:propose_worker(args.propose)
    elif args.check:
        runner.configure();validate_plan();print('Six learning rounds, disjoint splits, 66 frozen tests and shared budget verified')
    else:
        try:main()
        except Exception as exc:
            save(ROOT/'status.json',dict(state='blocked',at=time.time(),error=type(exc).__name__,detail=str(exc)))
            raise
