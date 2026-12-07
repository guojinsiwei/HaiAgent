"""Repair container-visible budget configuration without changing accounting."""
from pathlib import Path
import argparse,fcntl,hashlib,importlib.util,json,os,signal,sqlite3,subprocess,sys,time

P=Path('/data/share/lizh639');N=P/'kam-yz-engineering-rerun-20261029';C=P/'kam-yz-login-repair-20261030'
PY=P/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
TASKS={'313','793','697','492','301','247'}
sys.path.insert(0,str(N))
from dispatch import read,save,live,identity

PROBE=r'''
from pathlib import Path
import hashlib,json,sqlite3,tempfile,sys
from python.shared_budget import SharedBudget
p=Path('/control/task-budget-overrides.json')
cfg=json.loads(p.read_text()) if p.exists() else {}
ids=['313','793','697','492','301','247']
source=sqlite3.connect('file:/accounting/budget.sqlite?mode=ro',uri=True,timeout=120)
limits=dict(source.execute('select name,amount from limits'))
rows=[dict(task=t,visible_limit=cfg.get('webarena_verified/suz/'+t,8),
    ledger_limit=limits['bucket:webarena_verified/suz/'+t]) for t in ids]
passed=p.exists() and not p.is_symlink() and limits['total']==800 and all(r['visible_limit']==r['ledger_limit']==16 for r in rows)
checks={}
if passed:
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'budget.sqlite'
        target=sqlite3.connect(path);source.backup(target);target.close()
        def snapshot():
            with sqlite3.connect(path) as db:
                return (list(db.execute('select * from limits order by name')),list(db.execute('select * from calls order by id')))
        before=snapshot()
        for row in rows:
            budget=SharedBudget(dict(path=str(path),bucket='webarena_verified/suz/'+row['task'],total_limit_cny=800,bucket_limit_cny=row['visible_limit']))
            budget.close()
        checks['six_real_budget_initializers']=True
        checks['all_historical_calls_and_limits_unchanged']=snapshot()==before
        # The guard must still reject a stale cap; no new cap is authorized here.
        try:
            SharedBudget(dict(path=str(path),bucket='webarena_verified/suz/313',total_limit_cny=800,bucket_limit_cny=8))
        except ValueError as exc:
            checks['stale_8_yuan_rejected']='Existing budget limit' in str(exc)
        else: checks['stale_8_yuan_rejected']=False
        passed=all(checks.values())
source.close()
print(json.dumps(dict(passed=passed,config_exists=p.exists(),is_symlink=p.is_symlink(),
    config_sha256=hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None,
    rows=rows,checks=checks,model_calls=0,live_accounting_read_only=True)))
'''

def probe(label):
    cmd=['docker','run','--rm','--network','none','--runtime','runc','--cpus','1','--memory','1g',
        '--label','owner=lizh639','--label','experiment=yz-web-budget-mount-repair',
        '-e','CUDA_VISIBLE_DEVICES=','-e','NVIDIA_VISIBLE_DEVICES=void','-e','PYTHONPATH=/code',
        '-v',str(C/'control')+':/control:ro','-v',str(C/'accounting')+':/accounting:ro',
        '-v',str(C/'SUZ')+':/code:ro','suz-web-ocr-cpu:20261028','python','-c',PROBE]
    result=subprocess.run(cmd,capture_output=True,text=True,timeout=240)
    assert result.returncode==0,result.stderr[-1200:]
    data=json.loads(result.stdout);data.update(time=time.time(),cpu_only=True,network='none')
    save(N/'history'/('web-budget-'+label+'.json'),data)
    print(json.dumps({'phase':label,**data}),flush=True)
    return data

def repair():
    receipt=N/'history/web-budget-config-repair.json'
    assert not receipt.exists(),'Already repaired; use verify or inspect the receipt'
    before=probe('before-repair')
    assert not before['passed'] and before['is_symlink'] and not before['config_exists']
    path=C/'control/task-budget-overrides.json';canonical=N/'control/task-budget-overrides.json'
    assert path.is_symlink() and path.resolve()==canonical.resolve()
    approved=read(canonical)
    assert all(approved['webarena_verified/suz/'+task]==16 for task in TASKS)
    original_target=os.readlink(path)
    temporary=path.with_name('.task-budget-overrides.repair.json')
    assert not temporary.exists()
    temporary.write_bytes(canonical.read_bytes());temporary.replace(path)
    assert not path.is_symlink() and path.read_bytes()==canonical.read_bytes()
    after=probe('after-repair');assert after['passed']
    save(receipt,{'time':time.time(),'old_symlink_target':original_target,'config_sha256':after['config_sha256'],
        'approved_tasks':sorted(TASKS),'total_limit_cny':800,'accounting_modified':False,'before':before,'after':after})

def resume():
    receipt=N/'history/web-budget-six-resume.json'
    assert not receipt.exists(),'Already resumed; inspect current task state instead'
    assert read(N/'history/web-budget-config-repair.json').get('after',{}).get('passed')
    assert probe('before-resume')['passed']
    # Check source, exact worker readiness and the new guard before touching queue state.
    from dispatch_v2 import verify_worker_ready,allowance
    for root in [N,C]:
        spec=importlib.util.spec_from_file_location('release_'+root.name,root/'release_gate.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);module.verify()
        verify_worker_ready(root)
    jobs=read(N/'jobs.json');state=read(N/'queue-state.json')
    selected={k:r for k,r in state['rows'].items() if r['benchmark']=='webarena_verified' and r['task'] in TASKS}
    assert len(selected)==6
    roots=[P/name for name in ['kam-matched100-20261029','kam-repair-run-20261029','kam-stability-rollout-20261029',N.name,C.name]]
    for key,row in selected.items():
        assert row['stage']=='engineering_failure' and not live(row) and row.get('release_root')==str(C)
        task=row['task'];out=C/'environments/webarena_verified/runs/suz'/task
        assert out.exists() and not out.is_symlink() and out.resolve().parent==(C/'environments/webarena_verified/runs/suz').resolve()
        assert 'Existing budget limit cannot be silently changed' in str(read(out/'worker-status.json').get('error'))
        assert not (out/'run-config.json').exists(),'Unexpected model execution; review before retry'
        for root in roots:
            value=read(root/'environments/webarena_verified/runs/suz'/task/'result.json').get('official_score')
            assert not isinstance(value,(int,float)) or value<1,'Preserve any passing task'
        room,reservation=allowance(jobs[int(key)],C);assert room>=reservation
    old=read(N/'dispatch-process.json');assert live(old)
    command=Path('/proc',str(old['pid']),'cmdline').read_bytes().replace(b'\0',b' ').decode()
    assert str(N/'dispatch_v2.py') in command and not (N/'STOP').exists()
    save(N/'history/web-budget-dispatcher-before.json',old)
    os.kill(old['pid'],signal.SIGTERM)
    for _ in range(40):
        if not live(old):break
        time.sleep(.25)
    assert not live(old)
    lock=(N/'dispatch.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    state=read(N/'queue-state.json');save(N/'history/web-budget-queue-before.json',state)
    adopted={k:{'pid':r['pid'],'start_ticks':r['start_ticks']} for k,r in state['rows'].items() if r['stage']=='running' and live(r)}
    routes=read(N/'control/retry-routes.json');by_job={str(r['job']):r for r in routes['rows']}
    archived=[]
    for key in selected:
        row=state['rows'][key];assert row['stage']=='engineering_failure' and not live(row)
        source=C/'environments/webarena_verified/runs/suz'/row['task']
        dest=C/'history/web-budget-mount-failed-attempts'/row['task'];assert not dest.exists()
        dest.parent.mkdir(parents=True,exist_ok=True);source.rename(dest);archived.append(str(dest))
        previous={k:v for k,v in row.items() if k!='previous_attempts'}
        history=list(row.get('previous_attempts',[]));history.append(previous)
        for field in ['pid','start_ticks','score','agent_status','result','finished','remaining_cny','required_reservation_cny']:
            row.pop(field,None)
        row.update(stage='pending',reason='web_budget_mount_repaired',budget_mount_repaired_at=time.time(),previous_attempts=history)
        by_job[key].update(prior_directory=str(dest),reason='web_budget_mount_repaired',priority=-1)
    routes['rows']=list(by_job.values());routes['web_budget_mount_repaired_at']=time.time()
    save(N/'control/retry-routes.json',routes);save(N/'queue-state.json',state);lock.close()
    env=dict(os.environ,PATH=str(PY.parent)+':'+os.environ.get('PATH',''),CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
    with (N/'logs/dispatch.log').open('a') as log:
        proc=subprocess.Popen([str(PY),'-u',str(N/'dispatch_v2.py')],cwd=N,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
    launch={'pid':proc.pid,'start_ticks':identity(proc.pid),'started':time.time(),'script':'dispatch_v2.py',
        'selected':len(state['rows']),'release_sha256':old['release_sha256']}
    save(N/'dispatch-process.json',launch);time.sleep(5);assert proc.poll() is None,'Inspect dispatcher output before any retry'
    data={'time':time.time(),'resumed_tasks':sorted(TASKS),'jobs':sorted(map(int,selected)),
        'workers_preserved':adopted,'archived_prior_attempts':archived,'dispatcher':launch,'status':read(N/'status.json')}
    save(receipt,data);print(json.dumps(data),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('phase',choices=['audit','repair','verify','resume']);args=parser.parse_args()
    if args.phase=='repair':repair()
    elif args.phase=='resume':resume()
    else:
        result=probe(args.phase)
        if args.phase=='verify':assert result['passed']
