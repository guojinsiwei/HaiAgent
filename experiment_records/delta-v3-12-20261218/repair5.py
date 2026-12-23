"""Standalone five-job supplement to the sealed three-arm study. Run with the original venv."""
from offline5 import C,R,sha
import os, sys, json, subprocess, fcntl, datetime
import status
os.umask(0o077)
D=R.with_name(R.name+'-repair5')
targets={
 ('v2','multi-source-data-merger'):'aaba067a964d41428624c706ab0b0cf5',
 ('v3','polyglot-c-py'):'fd56457e60734983b3f82812ab4996f8',
 ('v2','gpt2-codegolf'):'913def9c82814dc9a12a23173397ba46',
 ('delta','make-doom-for-mips'):'ac53d97d26b94eca8e933b828024b3e1',
 ('v2','make-doom-for-mips'):'792613b368d04b4194f5dcedcfffddf8'}
wire='budget-overlay/hld-new/relay-h2.mjs'
def read(p):return json.loads(p.read_bytes())
def write(p,obj):
    with p.open('x') as f:json.dump(obj,f,indent=2)
def key(r):return r['arm'],r['task']
def safe():
    assert __debug__ and not any((p/f).exists() for p in (C,R,D) for f in ('STOP','PAID_START_HOLD','USER-STOP'))
    assert not any((D/f).exists() for f in ['launch-once.marker','admissions.json','spending.sqlite'])
def audit():
    safe()
    report=status.report(R,True)
    assert report['state']=='finished' and not report['supervisor_alive'] and not report['active']
    assert len([r for r in report['rows'] if r['valid']])==31
    assert {key(r) for r in report['rows'] if not r['valid']}==targets.keys()
    assert read(C/'prepared.json')['seal']==sha(R/'ready.json')
    assert set(r['attempt_id'] for r in read(R/'unresolved.json')['rows'])==set(targets.values())
    out=[]
    for r in read(R/'admissions.json')['rows']:
        if key(r) not in targets:assert r['engineering_clean'] and r['state']=='done';continue
        assert r['state']=='engineering_failure' and r['attempt_id']==targets[key(r)]
        live,=(R/'jobs'/r['job']).glob('*/agent/live')
        life=read(live.parent.parent/'lifecycle.json')
        assert life['attempt_id']==r['attempt_id'] and life['stage']=='cleanup_succeeded' and not life['failures']
        assert read(live/'provider-stop.json')==dict(reason='gpt_stream_transport_error',kind='protocol')
        events=list(map(json.loads,(live/'provider-events.jsonl').read_bytes().splitlines()))
        req=[e for e in events if e['event']=='request']
        assert len(req)==1+sum(e['event']=='settlement_accepted' for e in events)
        last=events[-1]
        assert last['event']=='reconciliation_required' and last['output_delivered'] is False and req[-1]['lease']==last['lease']
        headers=[e for e in events if e.get('lease')==last['lease'] and e['event']=='response_headers']
        a=dict(original=r['job'],arm=r['arm'],task=r['task'],oldAttempt=r['attempt_id'],oldLog=sha(live/'provider-events.jsonl'),
               rawVerifier=r['result']['reward'],lastLease=last['lease'],requests=len(req),headers=bool(headers),
               elapsed=round(last['time']-(headers or req)[-1]['time'],3))
        out.append(a)
    assert len(out)==5
    test=read(C/'offline5.json')
    assert test['wire']==sha(C/'wire-repair.mjs')=='48214ae100820e28b867f7ffd95b39c117fc3a3115ffbe7b81f7a96efde34027'
    assert test['guard']==sha(R/'budget-overlay/hld-new/relay-gpt-responses.mjs') and test['test']==sha(C/'wire-test.mjs')
    assert test['paid']==test['replays']==0 and test['known']==2 and test['unknown']==3
    return out
def stage():
    # Reuse only the original factory, its manifest checks and native pre-seal hooks.
    assert sha(C/'run.py')=='e17639d0f6e24891c33e6cf24eb5b5ce09f2f8f9ebc10d5920ef847fc1e3fd36'
    code=(C/'run.py').read_text().split('def verify():')[0]
    def edit(before,after):
        nonlocal code
        assert code.count(before)==1,before
        code=code.replace(before,after)
    edit("DEST=BASE/'tb2-delta-v3-12-20261218'","DEST=REPAIR")
    edit("shutil.copyfile(COMMON/name,PROJECT/'scripts'/name)","assert sha(COMMON/name)==sha(PROJECT/'scripts'/name)")
    edit('        original(path,obj)','        prepare_supplement(path,obj)\n        original(path,obj)')
    def adjust(path,obj):
        if path.name=='claimed-pending.json':
            for r in obj['rows']:
                if key(r) not in targets:r['state']='historical'
        if path.name=='budget-profile.json':obj['campaign_limit_microcny']=250_000_000
        if path.name=='experiment.json':obj['campaign_cny']=250
        if path.name=='protocol.json':
            obj['experiment']['campaign_cny']=obj['budget']['campaign_cny']=250
            p=path.parent/wire
            assert p.stat().st_nlink==1 and sha(p)==sha(R/wire)
            p.write_bytes((C/'wire-repair.mjs').read_bytes())
            obj['supplement5']=dict(primary=str(R),fresh=5,historical=31,wire=sha(p))
    env=dict(__file__=str(C/'run.py'),REPAIR=D,prepare_supplement=adjust)
    exec(compile(code,str(C/'run.py'), 'exec'),env)
    env['prepare']()
def verify(issues):
    safe()
    for f in ['paired-study.json','timing-plan.json','algorithm-source-lock.json','tasks.json','dispatch.py',
              'spending.py','timing_ingress.py','model_proxy.py','queue_policy.py','timing_binding.py','host_agent.py',
              'budget-overlay/hld-new/container-run.mjs','budget-overlay/hld-new/relay-gpt-responses.mjs']:
        assert sha(D/f)==sha(R/f),f
    proto=read(D/'protocol.json')
    assert proto.pop('supplement5')['wire']==sha(D/wire)==sha(C/'wire-repair.mjs')
    ref=read(R/'protocol.json')
    for k in ['experiment','budget']:ref[k]['campaign_cny']=250
    assert ref==proto,[k for k in proto if ref.get(k)!=proto[k]]
    rows=read(D/'claimed-pending.json')['rows']
    assert len(rows)==36 and {key(r) for r in rows if r['state']=='pending'}==targets.keys()
    assert sum(r['state']=='historical' for r in rows)==31
    assert not {r['job'] for r in rows}.intersection(read(R/'budget-profile.json')['jobs'])
    b=read(R/'budget-profile.json')
    b.update(campaign_limit_microcny=250_000_000,jobs=[r['job'] for r in rows])
    assert b==read(D/'budget-profile.json') and b['requests_per_task']==400 and b['tools_per_task']==600 and b['solver_seconds']==7200 and b['task_limit_microcny']==50000000
    probe="""import os,json,campaign,queue_policy
from timing_binding import trial_pin
from supplement_capacity import supplement_request_cap
campaign.validate()
rows=json.load(open('claimed-pending.json'))['rows']
p=json.load(open('timing-plan.json'))
assert supplement_request_cap()==4
todo=queue_policy.candidates(rows,[])
assert todo==[r for r in rows if r['state']=='pending'] and len(todo)==5
for r in todo:
    os.environ.update(TIMING_JOB=r['job'],PAIRED_TASK=r['task'])
    pin=trial_pin()
    assert pin['task']==r['task'] and pin['trialArm']==r['arm'] and pin['sourceHash']==p['sources'][r['arm']]
    assert pin['validation']==p['validation'] and pin['policy']==p['policies'][r['arm']]
    if pin['policy']:assert pin['policy']==json.load(open('budget-overlay/hld-new/'+pin['file']))
"""
    subprocess.run([D/'venv/bin/python','-B','-c',probe],cwd=D,check=True,timeout=180)
    for a in issues:a['newJob']=next(r['job'] for r in rows if key(r)==key(a))
    return dict(issues=issues,control=sha(C/'repair5.py'),primaryAdmissions=sha(R/'admissions.json'),
                seal=sha(D/'ready.json'),campaign=str(D),wire=sha(D/wire),offline=read(C/'offline5.json'))
if __name__=='__main__':
    with (C/'repair5.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        issues=audit()
        mode=sys.argv[1]
        if mode=='prepare' and not D.exists():stage()
        receipt=verify(issues)
        if mode=='prepare':
            if not (C/'repair5-ready.json').exists():write(C/'repair5-ready.json',receipt)
            assert receipt==read(C/'repair5-ready.json')
            print('Verified 5 fresh jobs, 31 historical, original sources and limits',receipt['seal'])
        elif mode=='launch':
            assert receipt==read(C/'repair5-ready.json') and not (C/'repair5-started.json').exists()
            safe()
            subprocess.run([D/'venv/bin/python','-B','dispatch.py','launch'],cwd=D,check=True,timeout=240)
            route=read(D/'ingress-verified.json')
            assert route['peer']=='86.53.207.207' and not route['fallback'] and route['origins'] and all(o['country']=='GB' for o in route['origins'])
            write(C/'repair5-started.json',dict(campaign=str(D),ingress=route,seal=receipt['seal'],utc=datetime.datetime.now(datetime.timezone.utc).isoformat()))
            print(route)
        else:raise ValueError(mode)
