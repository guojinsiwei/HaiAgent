"""Exact stopped-controller handoff after all retained paid workers drain."""
from pathlib import Path
import json,os,time,signal,subprocess,hashlib,fcntl,docker
R=Path(__file__).resolve().parent;V=R/'releases/v2'
def read(p):return json.loads(p.read_text())
def save(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2))
def proc(pid):
    p=Path('/proc',str(pid),'stat')
    if not p.exists():return None
    s=p.read_text().rsplit(')',1)[1].split()
    return {'state':s[0],'starttime':s[19]}
lock=(R/'handover-v2.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
assert not (R/'ACTIVATION-v2.json').exists(),'v2 activation already recorded'
assert read(V/'OFFLINE-VERIFY.json')['passed']
assert all(hashlib.sha256((V/n).read_bytes()).hexdigest()==h for n,h in read(V/'source-lock.json')['files'].items())
assert all(hashlib.sha256((R/n).read_bytes()).hexdigest()==h for n,h in read(R/'source-lock.json')['files'].items()),'old in-flight source changed'
handover=read(R/'EXECUTOR-REPAIR-HANDOVER.json');retired=read(R/'RETIRED-v1-CONTROLLERS.json');pending=[]
for q in handover['coordinators']:
    who=proc(q['pid'])
    assert q['key'] in retired and (not who or who['starttime']!=q['starttime'] or who['state'] in ('Z','X')),q
    for pid in q['active_workers']:
        state=proc(pid)
        if state and state['state'] not in ('Z','X'):pending.append(pid)
if pending:
    print(json.dumps({'state':'waiting_for_retained_workers','pids':pending}));raise SystemExit(2)
diagnostics=[];client=docker.from_env(timeout=30)
for arm,bench in [('A','osworld_verified'),('B','webarena_verified')]:
    out=V/'preflight'/arm/bench;check=read(out/'VERIFY.json')
    assert check['passed'] and check['paid_requests']==0 and check['actual_gui_actions']==1
    assert check['native_prefix_replay']['original_request_equivalent']
    assert not (out/'adapter-close-error.json').exists()
    for name in ('container.json','browser.json'):
        if not (out/name).exists():continue
        try:client.containers.get(read(out/name)['id'])
        except docker.errors.NotFound:pass
        else:raise AssertionError('Diagnostic container remains')
    if bench=='webarena_verified':assert read(out/'cleanup.json')['all_owned_containers_removed']
    diagnostics.append({'arm':arm,'benchmark':bench,'verification':check})
client.close()
receipts=[]
for q in handover['coordinators']:
    root=R/q['key'];progress=read(root/'progress.json')
    save(root/'progress-before-v2.json',progress)
    terminals=[];resolved={}
    for job in progress['active']:
        case=Path(job['case']);p=case/'episode/result.json'
        assert p.exists(),'No unknown request may be replayed'
        terminals.append({'task_id':job['task'],'result_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'status':read(p)['status']})
        result=read(p);error="TypeError: scroll() missing 1 required positional argument: 'clicks'"
        if result.get('status')=='engineering_failure' and result.get('error')==error:
            ledger={}
            for line in (case/'episode/cost-ledger.jsonl').read_text().splitlines():
                row=json.loads(line);ledger[row['id']]=row
            assert ledger and all(row['status']=='settled' for row in ledger.values()),'Unsettled request retained'
            cleanup=read(case/'episode/cleanup.json');assert cleanup['all_owned_containers_removed'] and not cleanup['errors']
            resolved[job['task']]={'error':error,'result_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),
                'requests_settled':len(ledger),'result_retained':True,'replay':False,'repair_release':str(V)}
    save(root/'RESOLVED-ENGINEERING-v2.json',resolved)
    receipts.append({'key':q['key'],'old':q,'retained_terminals':terminals})
save(R/'HANDOVER-v2.json',{'at':time.time(),'state':'old_controllers_retired','receipts':receipts,'diagnostics':diagnostics,'old_results_preserved':True,'replayed_tasks':0})
py='/data/share/lizh639/suz-osworld20-20261023/.venv/bin/python'
loader='/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py'
pids={}
for q in handover['coordinators']:
    arm,bench=q['key'].split('/')
    env=dict(os.environ,ZH_PAIR_ARM_ROOT=str(R/arm),PYTHONDONTWRITEBYTECODE='1')
    with (R/(arm+'-'+bench+'-v2.log')).open('x') as stream:
        p=subprocess.Popen([py,loader,py,'-B','-u',str(V/'batch.py'),'run','--benchmark',bench,'--resume'],
            env=env,stdout=stream,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,start_new_session=True)
    pids[q['key']]={'pid':p.pid,'starttime':proc(p.pid)['starttime']}
    save(R/'ACTIVATION-v2.json',{'at':time.time(),'coordinators':pids,'release':str(V),'source_lock_sha256':hashlib.sha256((V/'source-lock.json').read_bytes()).hexdigest(),'retained_original_activation':str(R/'ACTIVATION.json')})
print(json.dumps(pids))
