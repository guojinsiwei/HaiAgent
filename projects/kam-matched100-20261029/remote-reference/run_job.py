"""Run one frozen SUZ task or one zero-inference benchmark preflight."""
import argparse,json,os,subprocess,sys,time
from pathlib import Path
R=Path(__file__).resolve().parent;B=R.parent/'opencua-baseline-516-20261026'
def read(p):
    try:return json.loads(p.read_text())
    except (OSError,ValueError):return {}
def output(job,probe=False):
    root=R/'environments'/job['benchmark']
    if job['benchmark']=='androidworld':return root/('preflight' if probe else 'runs')/'androidworld/suz'/job['task']
    return root/('preflights' if probe else 'runs/suz')/job['task']
def main():
    p=argparse.ArgumentParser();p.add_argument('--job',required=True,type=int);p.add_argument('--preflight',action='store_true');a=p.parse_args()
    if not a.preflight and a.job not in {i for rows in read(R/'evaluation-cohort-v2.json')['selected_jobs'].values() for i in rows}:raise RuntimeError('Task excluded from light-dependency cohort v2')
    if not a.preflight and str(a.job) in read(R/'task-holds.json').get('jobs',{}):raise RuntimeError('Task individually paused: see task-holds.json')
    from release_gate import verify
    release=verify();jobs=read(R/'jobs.json');job=jobs[a.job];b=job['benchmark'];root=R/'environments'/b
    rows=read(root/'task-manifest.json')['tasks'];index=next(i for i,row in enumerate(rows) if row['id']==job['task'])
    if not a.preflight:
        gate=read(R/'gates'/(b+'.json'))
        assert gate.get('passed') and gate['release_sha256']==release['release_sha256'],'Missing current benchmark gate'
    if b=='osworld':
        command=[str(root/'.venv/bin/python'),'-u',str(root/('preflight_os.py' if a.preflight else 'worker.py'))]
        command+=['--task-id',job['task']] if a.preflight else ['--index',str(index),'--mode','suz']
    else:
        interpreter=B/('webarena_verified/.venv/bin/python' if b=='webarena_verified' else 'osworld-repair2/.venv/bin/python')
        if a.preflight and b=='webarena_verified':subprocess.run([str(interpreter),str(R/'preflight_web_grader.py')],check=True,cwd=R)
        command=[str(interpreter),'-u',str(root/'launch.py'),'--task',rows[index]['path']]+(['--preflight'] if a.preflight else [])
    proc=subprocess.run(command,cwd=root,env=dict(os.environ,CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1'))
    if proc.returncode:raise RuntimeError('Benchmark worker exited '+str(proc.returncode))
    if a.preflight:
        if b=='osworld':assert read(root/'runtime-ready.json').get('passed')
        elif b=='androidworld':assert read(root/'ready-androidworld.json').get('passed')
        else:assert read(output(job,True)/'deployment.json').get('stage')=='preflight_passed'
        (R/'gates'/(b+'.json')).write_text(json.dumps({**release,'benchmark':b,'example_task':job['task'],'time':time.time(),'model_calls':0},indent=2))
    else:
        out=output(job);result=read(out/'result.json')
        assert result.get('official_score') is not None,'Missing official score: '+str(result)
        if result.get('error') or result.get('grading_error'):raise RuntimeError(str(result.get('error') or result.get('grading_error')))
        # Confirm the actual paid run created the converter-backed controller.
        controller=read(out/'controller.json')
        assert controller,'New five-role controller snapshot missing'
        events=[json.loads(line) for line in (out/'agent.jsonl').read_text().splitlines()]
        assert any(e.get('event')=='role_output' and e.get('role')=='converter' for e in events),'Converter never executed'
        from record_archive import archive_trial
        archive_trial(out)
    print(json.dumps(dict(job=a.job,benchmark=b,preflight=a.preflight,passed=True,time=time.time())),flush=True)
if __name__=='__main__':main()
