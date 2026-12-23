"""One clean replacement after the primary has drained. No provider replay or policy update."""
import json,hashlib,fcntl,sys,os,time,shutil,subprocess,importlib.util,tarfile
from pathlib import Path
from datetime import datetime,timezone
here=Path(__file__).resolve().parent
assert __debug__ and here==Path('/mnt/data3/surf3/delta2-harness-v8p-20261214')
main=here.parent/'tb2-delta2-v8p-expanded-20261214'
other=main.with_name(main.name+'-sse1')
job='timing-f52486e4-03-challenger-prove-plus-comm'
attempt='ddb73af13c7d4b909514adcc5482498e'
record=here/'repair-state.json'
meta=here/'repair.json'
node=here.parent/'delta2-harness-v8-20261214/node'
def read(p):return json.loads(p.read_bytes())
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def rows(c):return read(c/'admissions.json')['rows']
def ready(c):return read(c/'claimed-pending.json')['rows']
def mark(state,**kw):
    f=record.with_suffix('.tmp')
    f.write_text(json.dumps(dict(state=state,pid=os.getpid(),utc=datetime.now(timezone.utc).isoformat(),**kw),indent=2))
    f.replace(record)
def allowed():
    return not any((c/s).exists() for c in (here,main,other) for s in ('STOP','USER-STOP','stop.request','stop.json','STOP-REPAIR'))
def source():
    assert allowed()
    assert sha(main/'ready.json')=='9ac0c4526856471e5b176a45d91fe9f5c87538e1aff16278101c9e0a3a14ad27'
    assert sha(node)=='e237a2839d0cbdc9a9a2adda1a184afc0f5b20306ffbe923af5686550472d8a8'
    for n,h in read(here/'manifest.json').items():assert sha(here/n)==h
    r,=[r for r in rows(main) if r['job']==job]
    assert r['attempt_id']==attempt and r['state']=='engineering_failure' and r['engineering_clean'] is False
    assert r['result']['reward']==0 and not r['result']['collection_failures'] and r['result']['lifecycle_status']=='succeeded'
    t,=(main/'jobs'/job).glob('*/agent/live')
    assert read(t/'provider-stop.json')==dict(reason='gpt_corrupt_stream_metered',kind='protocol')
    assert read(t/'agent-exit.json')['attempt_id']==attempt
    assert sha(t/'provider-events.jsonl')=='5ce6feb96e5a7f7e8fe4ef028ef6ef54b8e68b9b05c679100fc090dcbd10b30a'
    logs=[json.loads(s) for s in (t/'provider-events.jsonl').read_bytes().splitlines()]
    leases=lambda k:[e['lease'] for e in logs if e['event']==k]
    assert len(set(leases('request')))==5 and leases('request')==leases('llm_identity')==leases('settlement_accepted')
    assert not any(e['event']=='reconciliation_required' for e in logs)
    assert logs[-4]['event']=='response' and logs[-4]['code']=='gpt_corrupt_stream_metered' and logs[-4]['complete'] is False
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    obj=importlib.util.module_from_spec(spec);spec.loader.exec_module(obj)
    return obj
def validate():
    source()
    orig=read(main/'ready.json')['files']
    assert not (other/'launch-once.marker').exists() and not (other/'admissions.json').exists()
    extra=read(other/'ready.json')['files']
    assert set(orig)==set(extra)
    def payload(archive):
        with tarfile.open(archive) as bundle:
            return [(m.name,m.type,m.mode,m.size,m.linkname,hashlib.sha256(bundle.extractfile(m).read()).hexdigest()
                    if m.isfile() else None) for m in bundle]
    for k,h in orig.items():
        assert sha(other/k)==extra[k] and sha(main/k)==h,k
        if k=='adaptive-src.tar.gz':
            assert payload(main/k)==payload(other/k)
        elif k not in ('claimed-pending.json','budget-profile.json'):
            assert h==extra[k],k
    b=read(main/'budget-profile.json')
    d=read(other/'budget-profile.json')
    assert {**b,'jobs':d['jobs']}==d and d['jobs']==[r['job'] for r in ready(other)]
    initial={(r['task'],r['arm']):r['job'] for r in ready(main)}
    assert len(initial)==len(ready(other))==40
    for row in ready(other):
        original=initial[row['task'],row['arm']]
        if original==job:assert row['state']=='pending' and row['job']!=job
        else:assert row['state']=='historical' and row['job']==original
    target,=[r for r in ready(other) if r['state']=='pending']
    assert target['task']=='prove-plus-comm' and target['arm']=='challenger'
    subprocess.run([other/'venv/bin/python','-B','-c',"""import campaign,json
from queue_policy import candidates
campaign.validate()
rows=json.load(open('claimed-pending.json'))['rows']
assert [r['job'] for r in candidates(rows,[])]==[r['job'] for r in rows if r['state']=='pending']"""],cwd=other,check=True)
    return dict(original=job,oldAttempt=attempt,replacement=target['job'],extra=str(other),program=sha(Path(__file__)),
                seal=sha(other/'ready.json'),maxAttempts=1,requireRemainingMicroCny=50000000)
def prepare():
    source()
    assert not meta.exists()
    if not other.exists():
        stage=load('v8_stage',here/'delta2_harness_v8p/scripts/stage-v8.py')
        host=stage.host_module()
        write=host.write
        original={(r['task'],r['arm']):r['job'] for r in ready(main)}
        def tag(p,val):
            if p.name=='claimed-pending.json':
                for r in val['rows']:
                    old=original[r['task'],r['arm']]
                    if old!=job:r.update(job=old,state='historical')
            if p.name=='protocol.json':
                load('usage_patch',here/'usage_patch.py').install(p.parent,val)
                shutil.copyfile(main/'model_proxy.py',p.parent/'model_proxy.py')
                prev=read(main/'protocol.json')
                for k in ('comparison','purpose','historical_exposure'):val[k]=prev[k]
            write(p,val)
        host.write=tag
        stage.host_module=lambda:host
        stage.stage(here/'registration',other,node=node,task_cache=here/'official')
    receipt=validate()
    with meta.open('x') as f:json.dump(receipt,f,indent=2)
    mark('prepared');print(json.dumps(receipt))
def watch():
    mark('waiting_for_primary')
    while allowed():
        h=read(main/'health.json')
        if h['state']=='finished':break
        if h['state'] in ('held_authentication','held_reconciliation','draining','aborted','paused','stopped','failed'):
            raise RuntimeError('primary on hold')
        time.sleep(20)
    assert allowed() and h['state']=='finished' and not h['active']
    assert len(rows(main))==40 and all(r['state'] in ('done','engineering_failure') for r in rows(main))
    b=h['spending']
    assert not b['halt_reason'] and b['limit_microcny']==2000000000 and b['remaining_microcny']>=50000000
    assert validate()==read(meta) and allowed()
    mark('dispatching',remaining=b['remaining_microcny'])
    subprocess.run([other/'venv/bin/python','-B','dispatch.py','launch'],cwd=other,check=True,timeout=300)
    rec=read(other/'ingress-verified.json')
    assert not rec['fallback'] and rec['peer']=='86.53.207.207' and rec['origins'] and all(o['country']=='GB' for o in rec['origins'])
    mark('running',ingress=rec)
    while allowed():
        if (other/'health.json').is_file():
            h=read(other/'health.json')
            if h['state']=='finished':
                row,=[r for r in rows(other) if r['state']!='historical']
                assert row['attempt_id']!=attempt and row['job']==read(meta)['replacement']
                mark('finished' if row.get('engineering_clean') and row['state']=='done' else 'review_needed',
                     result=row['state'],score=row.get('result',{}).get('reward'))
                return
            if h['state'].startswith('held') or h['state'] in ('draining','aborted','failed','stopped'):break
        time.sleep(20)
    mark('review_needed')
if __name__=='__main__':
    assert len(sys.argv)==2 and sys.argv[1] in ('prepare','arm','watch')
    with (here/'repair.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if sys.argv[1]=='prepare':prepare()
        elif sys.argv[1]=='arm':
            assert validate()==read(meta) and read(record)['state']=='prepared'
            with (here/'repair.log').open('xb') as log:
                child=subprocess.Popen([sys.executable,'-u','-B',__file__,'watch'],cwd=here,start_new_session=True,
                    stdin=subprocess.DEVNULL,stdout=log,stderr=log)
            print('registered',child.pid)
        else:
            try:watch()
            except Exception as ex:
                mark('review_needed',error=type(ex).__name__,detail=str(ex)[:160]);raise
