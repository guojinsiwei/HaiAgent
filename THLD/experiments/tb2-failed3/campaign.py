import os, sys, json, subprocess, time
from pathlib import Path
R=Path(__file__).resolve().parent
OLD=Path('/mnt/sdb/home/lizh639/tb2-hld-v9-failed8-20261022')
PY=OLD/'venv/bin/python'
TASKS=['chess-best-move','gcode-to-text','polyglot-c-py']
PREFLIGHT='preflight-02'
def run(task,offline):
    job=(PREFLIGHT+'-' if offline else 'thld-')+task
    out=R/(PREFLIGHT if offline else 'jobs')
    cmd=[str(PY),str(R/'entry_harbor.py'),'run','-p',str(OLD/'dependencies/official/tasks'/task),'-a','agents:Offline' if offline else 'agents:THLD','--env','docker','-n','1','-k','1','-r','0','--verifier-timeout-multiplier','1','--job-name',job,'-o',str(out)]
    env=dict(os.environ,PAIRED_TASK=task,PAIRED_ATTEMPT_ID=job)
    if not offline: env['SCORE_SNAPSHOT_ACCEPTANCE']='1'
    (R/('status.json' if offline else 'paid-status.json')).write_text(json.dumps(dict(task=task,phase='preflight' if offline else 'solving',time=time.time())))
    with (R/(job+'.log')).open('x') as log:
        result=subprocess.run(cmd,cwd=R,env=env,stdout=log,stderr=log)
    reports=list((out/job).glob('*/verifier/ctrf.json'))
    if len(reports)!=1: raise RuntimeError(f'{job}: official report missing, exit={result.returncode}')
    report=json.loads(reports[0].read_text())['results']
    if report['summary']['tests']<=0 or len(report['tests'])!=report['summary']['tests']:raise RuntimeError('Incomplete official report')
    trial=reports[0].parents[1]
    native=json.loads((trial/'result.json').read_text())
    if native.get('exception_info'):raise RuntimeError(f'{job}: native exception')
    return dict(task=task,trial=str(trial),reward=(trial/'verifier/reward.txt').read_text().strip(),tests=report['summary'])
if __name__=='__main__':
    offline='--preflight' in sys.argv
    if not offline:
        os.environ['THLD_MODEL_KEY']=json.load(sys.stdin)['key']
    (R/(PREFLIGHT+'-started.json' if offline else 'started.json')).open('x').write(json.dumps(dict(time=time.time(),paid_retries=0)))
    if not offline:
        deadline=time.monotonic()+3600
    results=[]
    for task in TASKS:
        if not offline:
            while True:
                p=R/(PREFLIGHT+'-results.json')
                try: checks=json.loads(p.read_text()) if p.exists() else []
                except json.JSONDecodeError: checks=[]
                check=next((row for row in checks if row['task']==task),None)
                if check is not None or time.monotonic()>=deadline: break
                (R/'paid-status.json').write_text(json.dumps(dict(phase='waiting_preflight',task=task,time=time.time())))
                time.sleep(10)
            if check is None or 'engineering_failure' in check:
                results.append(dict(task=task,engineering_failure='Official preflight failed or wait expired; paid attempt not launched'))
                (R/'results.json').write_text(json.dumps(results,indent=2))
                continue
        try: results.append(run(task,offline))
        except Exception as error:
            results.append(dict(task=task,engineering_failure=str(error)))
        (R/(PREFLIGHT+'-results.json' if offline else 'results.json')).write_text(json.dumps(results,indent=2))
    if offline and any('engineering_failure' in row for row in results):
        raise RuntimeError('One or more official preflights failed; paid launch remains blocked')
    (R/(PREFLIGHT+'-complete.json' if offline else 'finished.json')).write_text(json.dumps(dict(time=time.time(),results=results),indent=2))
    if not offline:
        subprocess.run([str(PY),str(R/'collect.py')],cwd=R,check=False)
