"""Audited CPU-only capacity increase; preserve and adopt every active worker."""
import hashlib,importlib.util,json,os,signal,subprocess,sys,tempfile,time
from pathlib import Path
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R))
def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v):
    t=p.with_suffix('.scale.tmp');t.write_text(json.dumps(v,indent=2));t.replace(p)
def replace(s,a,b):
    assert s.count(a)==1,(a,s.count(a))
    return s.replace(a,b)

def main():
    from release_gate import verify
    from run_job import output
    from dispatch import process_identity,recover_active
    import docker
    original=verify();lock=read(R/'release-lock.json');jobs=read(R/'jobs.json')
    stamp=str(time.time_ns());history=R/'deployment-history'/('scale24-'+stamp);history.mkdir()
    changes={}
    p=R/'dispatch.py';s=p.read_text()
    s=replace(s,"LIMITS={'osworld':5,'webarena_verified':6,'androidworld':4}","LIMITS={'osworld':10,'webarena_verified':6,'androidworld':8}")
    s=replace(s,'sum(old.values())+len(active)>=15','sum(old.values())+len(active)>=24')
    changes[p]=s
    for b in ['osworld','androidworld','webarena_verified']:
        p=R/'environments'/b/'runtime_guard.py';s=p.read_text()
        start=s.index('@contextlib.contextmanager');end=s.index('\ndef install_docker_reads',start)
        s=s[:start]+'''@contextlib.contextmanager
def startup_slot(label):
    CONTROL.mkdir(exist_ok=True)
    started=time.monotonic();selected=None;slot=None
    # Slot zero cooperates with existing workers holding the original lock.
    while selected is None:
        for index in range(3):
            name='environment-start.lock' if index==0 else 'environment-start-'+str(index)+'.lock'
            handle=(CONTROL/name).open('a')
            try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:handle.close();continue
            selected=handle;slot=index;break
        if selected is None:
            if time.monotonic()-started>14400:raise TimeoutError('Environment admission wait exceeded four hours')
            time.sleep(1)
    try:
        with (CONTROL/'startup-events.jsonl').open('a') as f:
            f.write(json.dumps(dict(time=time.time(),pid=os.getpid(),label=label,event='acquired',slot=slot,wait_seconds=time.monotonic()-started))+'\\n')
        yield
    finally:
        with (CONTROL/'startup-events.jsonl').open('a') as f:
            f.write(json.dumps(dict(time=time.time(),pid=os.getpid(),label=label,event='released',slot=slot))+'\\n')
        selected.close()

''' + s[end:]
        changes[p]=s
    p=R/'environments/webarena_verified/launch.py';s=p.read_text()
    s=replace(s,"network.reload();write(out/'network-inspect.json',network.attrs)","network.reload();write(out/'network-inspect.json',network.attrs)\n                if not network.attrs.get('Containers'):network.remove()")
    changes[p]=s
    for p,s in changes.items():
        compile(s,str(p),'exec');assert str(p.relative_to(R)) in lock['files']
        target=history/p.relative_to(R);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(p.read_bytes())
    # Exercise semaphore using isolated files and zero model/environment calls.
    with tempfile.TemporaryDirectory(prefix='suz-startslots-') as tmp:
        test=Path(tmp)/'guard.py';test.write_text(changes[R/'environments/osworld/runtime_guard.py'])
        code="import importlib.util,pathlib,sys,time; p=pathlib.Path(sys.argv[1]); spec=importlib.util.spec_from_file_location('guard',p/'guard.py'); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m); m.CONTROL=p; exec('with m.startup_slot(\"test\"):\\n time.sleep(1.2)')"
        children=[subprocess.Popen([sys.executable,'-c',code,tmp]) for _ in range(7)]
        assert all(c.wait()==0 for c in children)
        events=[json.loads(x) for x in (Path(tmp)/'startup-events.jsonl').read_text().splitlines()]
        count=peak=0
        for e in events:
            count+=1 if e['event']=='acquired' else -1;peak=max(peak,count);assert 0<=count<=3
        assert count==0 and peak==3
    client=docker.from_env(timeout=90);removed=[]
    # Empty networks only, owned by this exact experiment. Containers/results stay.
    for net in client.networks.list(filters={'label':['owner=lizh639','experiment=suz-semantic-3bench-20261027']}):
        net.reload()
        if not net.name.startswith('suz-sem50-web-') or net.attrs.get('Containers'):continue
        save(history/(net.id+'.network.json'),net.attrs);net.remove();removed.append(net.id)
    # Repeated allocation validates free address pools and cleanup, without models.
    for cycle in range(2):
        nets=[]
        try:
            for n in range(6):nets.append(client.networks.create('suz-scale-probe-'+stamp+'-'+str(cycle)+'-'+str(n),labels={'owner':'lizh639','experiment':'suz-scale-network-probe'}))
        finally:
            for n in nets:n.reload();assert not n.attrs.get('Containers');n.remove()
    status=read(R/'status.json');pid=status['pid'];identity=process_identity(pid)
    assert identity and str(R/'dispatch.py') in identity['command']
    os.kill(pid,signal.SIGSTOP)
    changed=False
    try:
        # A stopped scheduler cannot race state edits or launch duplicate jobs.
        status=read(R/'status.json');state=read(R/'queue-state.json')
        assert status['pid']==pid
        recover_active(state,jobs,original)
        save(history/'status.json',status);save(history/'queue-state.json',state)
        (history/'release-lock.json').write_bytes((R/'release-lock.json').read_bytes())
        retried=[]
        for i in list(state['failed']):
            j=jobs[i]
            if j['benchmark']!='webarena_verified':continue
            out=output(j);d=read(out/'deployment.json')
            if 'all predefined address pools have been fully subnetted' not in d.get('error',''):continue
            assert not (out/'result.json').exists()
            assert not (out/'cost-ledger.jsonl').exists() or not (out/'cost-ledger.jsonl').read_text().strip()
            target=R/'preserved-engineering-attempts'/('scale24-'+stamp)/j['task'];target.parent.mkdir(parents=True,exist_ok=True)
            out.rename(target)
            for key in ['started','done','failed']:state[key]=[x for x in state[key] if x!=i]
            retried.append(dict(job=i,task=j['task'],old_output=str(target),prior_model_calls=0))
        for p,s in changes.items():
            p.write_text(s);lock['files'][str(p.relative_to(R))]=sha(p)
        changed=True
        lock.update(revised_at=time.time(),revision_reason='CPU capacity 24; three cold-start slots; remove empty owned Web networks after recording')
        save(R/'release-lock.json',lock);new_hash=sha(R/'release-lock.json')
        for b in ['osworld','webarena_verified','androidworld']:
            p=R/'gates'/(b+'.json');g=read(p)
            assert g['passed'] and g['release_sha256']==original['release_sha256']
            save(history/(b+'-gate.json'),g)
            g.update(prior_release_sha256=original['release_sha256'],release_sha256=new_hash,infrastructure_revision=lock['revision_reason'],task_action_and_grading_code_unchanged=True,capacity_probe=dict(max_simultaneous_boots=3,network_cycles=2,networks_each_cycle=6,model_calls=0))
            save(p,g)
        save(R/'queue-state.json',state);save(R/'adoption.json',dict(active=status['active']))
        verify()
        os.kill(pid,signal.SIGTERM);os.kill(pid,signal.SIGCONT)
        for _ in range(50):
            if not process_identity(pid):break
            time.sleep(.1)
        assert not process_identity(pid)
        with (R/'queue.log').open('a') as f:
            proc=subprocess.Popen([sys.executable,'-u',str(R/'dispatch.py')],cwd=R,stdout=f,stderr=f,start_new_session=True)
        receipt=dict(time=time.time(),old_pid=pid,new_pid=proc.pid,adopted_workers=status['active'],worker_signals=0,limits=dict(osworld=10,webarena_verified=6,androidworld=8),max_total=24,max_startups=3,removed_empty_networks=removed,clean_requeued=retried,release_sha256=new_hash,history=str(history),budget_unchanged=True)
        save(R/'scale24-receipt.json',receipt)
        print(json.dumps({k:v for k,v in receipt.items() if k not in ['adopted_workers','removed_empty_networks','clean_requeued']},indent=2))
        print(json.dumps(dict(adopted=len(status['active']),empty_networks_removed=len(removed),requeued=len(retried))))
    except BaseException:
        if not changed and process_identity(pid):os.kill(pid,signal.SIGCONT)
        raise
if __name__=='__main__':main()
