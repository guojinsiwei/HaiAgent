"""One independent repair attempt per affected unsuccessful original case."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from sage3.experiment import collect
from sage3.maintenance import export
from sage3.records import write_json
from surf_verified import ROOT, check_pins, read


def affected(directory):
    grade_path=directory/'grade.json'
    if not grade_path.exists():
        return []
    grade=read(grade_path)
    if 'elapsed_seconds' not in grade or grade.get('score')==1:
        return []
    reasons=[]
    if grade.get('status') in {'evaluation_error','execution_error','solve_error'}:
        reasons.append(grade['status'])
    result=directory/'result.json'
    if result.exists() and read(result).get('status')=='protocol_error':
        reasons.append('protocol_error')
    events=directory/'events.jsonl'
    if events.exists() and any(json.loads(line).get('event')=='invalid_action' and
                               'source_request' in json.loads(line) for line in events.read_text().splitlines()):
        reasons.append('invalid_solver_action')
    return reasons


def batch(reference):
    check_pins()
    reference=reference.resolve()
    if reference==ROOT or not (reference/'launch.json').exists():
        raise ValueError('requires a distinct existing original experiment')
    (ROOT/'measured').mkdir(exist_ok=False)
    selection=read(ROOT/'selection.json')
    ids={r['uuid'] for r in selection['tasks']}
    jobs=selection['jobs']
    pending={}
    dispatched={}
    write_json(ROOT/'batch-start.json',dict(pid=os.getpid(),at=time.time(),reference=str(reference),
        jobs=jobs,scope='Only unsuccessful cases with protocol/execution/evaluation evidence; one fresh attempt each',
        unknown_request_replay=False,repair=selection['repair']))
    def one(ident):
        with (ROOT/(ident+'.log')).open('x') as log:
            return subprocess.run([sys.executable,'-Bu',str(ROOT/'surf_verified.py'),'--one',ident],stdout=log,stderr=log).returncode
    with ThreadPoolExecutor(jobs) as pool:
        while True:
            for ident,future in list(pending.items()):
                if future.done():
                    code=future.result()
                    dispatched[ident].update(returncode=code,finished_at=time.time())
                    if code:
                        directory=ROOT/'measured'/ident
                        directory.mkdir(exist_ok=True)
                        path=directory/'grade.json'
                        grade=read(path) if path.exists() else dict(task_id=ident,score=None)
                        grade.update(status='worker_error',returncode=code,elapsed_seconds=None)
                        write_json(path,grade)
                    del pending[ident]
                    collect(ROOT)
            candidates=[]
            for directory in (reference/'measured').iterdir():
                if directory.name in ids and directory.name not in dispatched:
                    reasons=affected(directory)
                    if reasons:
                        candidates.append((directory.name,reasons))
            if not (ROOT/'USER-STOP').exists():
                for ident,reasons in sorted(candidates)[:max(0,jobs-len(pending))]:
                    dispatched[ident]=dict(reasons=reasons,started_at=time.time(),original=str(reference/'measured'/ident))
                    write_json(ROOT/'repair-queue.json',dispatched)
                    pending[ident]=pool.submit(one,ident)
            write_json(ROOT/'repair-progress.json',dict(at=time.time(),started=len(dispatched),active=list(pending),
                completed=sum('finished_at' in r for r in dispatched.values()),eligible_waiting=len(candidates),
                original_finished=(reference/'batch-finish.json').exists()))
            if not pending and ((ROOT/'USER-STOP').exists() or (reference/'batch-finish.json').exists() and not candidates):
                break
            time.sleep(10)
    write_json(ROOT/'repair-queue.json',dispatched)
    export(ROOT/'measured',ROOT/'repair-cases.jsonl')
    report=collect(ROOT)
    write_json(ROOT/'batch-finish.json',dict(at=time.time(),rerun=len(dispatched),completed=report['completed']))


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--reference',required=True,type=Path)
    batch(parser.parse_args().reference)
