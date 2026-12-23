"""Re-use the signed three-arm factory, with a separate registration for v3 alone."""
from stage import H,B,C,T,V,N,read,write,sha,digest
import json,sys,os,fcntl,subprocess
Q=B/'tb2-gpt62sol-paired30-20261211-r2'
D=B/('tb2-'+H.name)
tasks=['reshard-c4-data','hf-model-inference']
def refs():
    lock=read(Q/'algorithm-source-lock.json')['arms']['hld-new']
    assert digest(lock['sources'])==N
    result=[]
    for task in tasks:
        assert task not in read(T/'timing-plan.json')['tasks']
        r,=[r for r in read(Q/'admissions.json')['rows'] if r['arm']=='hld-new' and r['task']==task and r['state']=='done' and r['engineering_clean']]
        f,=(Q/'jobs'/r['job']).glob('*/agent/live/loaded-candidate.json')
        x=read(f)
        assert all(x['loaded'][k]==lock['sources'][k] for k in lock['modules'])
        v=read(f.parents[2]/'result.json')
        assert v['verifier_result']['rewards']['reward']==r['result']['reward'] and v['task_name']==task
        events=list(map(json.loads,f.with_name('provider-events.jsonl').read_bytes().splitlines()))
        req={e['lease']:e for e in events if e['event']=='request'}
        ok={e['lease']:e for e in events if e['event']=='settlement_accepted'}
        ids={e['lease']:e for e in events if e['event']=='llm_identity'}
        assert req and req.keys()==ids.keys()==ok.keys() and all(req[k]['requested_model']=='gpt-6.2-sol' and req[k]['endpoint']=='https://api-cn.relaycore.cn/v1/responses' for k in req)
        assert {e['returned_model'] for e in ids.values() if e['returned_model']}=={'gpt-6.2-sol'}
        assert not r['result']['usage']['unknownUsageRequests']
        result.append(dict(task=task,score=r['result']['reward'],old=str(f.parents[2]),tokens=sum(e['tokens'] for e in ok.values()),checksum=v['task_checksum'],requested_model='gpt-6.2-sol',returned_alias='gpt-6.2-sol',missing_model=sum(not e['returned_model'] for e in ids.values()),requests=len(req),source=N))
    assert [r['score'] for r in result]==[1,0]
    return result
def stage(baseline):
    assert sha(C/'run.py')=='e17639d0f6e24891c33e6cf24eb5b5ce09f2f8f9ebc10d5920ef847fc1e3fd36'
    code=(C/'run.py').read_text().split('def verify():')[0]
    def change(a,b):
        nonlocal code
        assert code.count(a)==1,a
        code=code.replace(a,b)
    change("DEST=BASE/'tb2-delta-v3-12-20261218'","DEST=D")
    change("REG=HERE/'registration'","REG=H/'registration'")
    change("tasks=old['tasks']\nassert len(set(tasks))==len(tasks)==12","tasks=selection")
    change("policy=old['policies']['monitor-off']","policy=old['policies']['monitor-off']\narms=['v3']\nsources={'v3':SRC}")
    change("policies={'delta':None,'v2':policy,'v3':policy}","policies={'v3':policy}")
    change("historicalRoster=old['validation']","historicalRoster=digest(baseline)")
    change("historical_exposure='All 12 original tasks from '+old['validation']","historical_exposure=str(Q)")
    change("comparison='Fresh Delta, fixed Monitor-off v2, and integrated Planner v3'","comparison='v3 vs historical frozen Delta, two tasks'")
    change("shutil.copyfile(COMMON/name,PROJECT/'scripts'/name)","assert sha(COMMON/name)==sha(PROJECT/'scripts'/name)")
    change("assert arms==['delta','v2','v3']","assert arms==['v3']")
    change("'ARMS[i%3:]+ARMS[:i%3]'","'ARMS'")
    change("'len(names)!=12 or len(set(names))!=12'","'len(names)!=2 or len(set(names))!=2'")
    change("'Expected 12 unique frozen tasks'","'Expected 2 unique frozen tasks'")
    change('task_cache=HIST','task_cache=Q')
    change('            bind_arms(path.parent,obj)',"""            bind_arms(path.parent,obj)
            wire=path.parent/'budget-overlay/hld-new/relay-h2.mjs'
            assert wire.stat().st_nlink==1 and sha(wire)==sha(T/'budget-overlay/hld-new/relay-h2.mjs')
            assert sha(HERE/'wire-repair.mjs')==read(HERE/'offline5.json')['wire']
            shutil.copyfile(HERE/'wire-repair.mjs',wire)
            obj['wire_sha']=sha(wire)""")
    env=dict(__file__=str(C/'run.py'),H=H,D=D,T=T,Q=Q,selection=tasks,baseline=baseline)
    exec(compile(code,str(C/'run.py'),'exec'),env)
    env['prepare']()
def check(baseline):
    assert not any((d/k).exists() for k in ['HOLD','STOP','USER-STOP','PAID_START_HOLD'] for d in [D,H])
    assert not any((D/n).exists() for n in ['launch-once.marker','admissions.json','spending.sqlite'])
    p=read(D/'protocol.json')
    for k in ['endpoint','model','reasoning_effort','benchmark','commit']:
        assert p[k]==read(Q/'protocol.json')[k]==read(T/'protocol.json')[k],k
    assert p['selection']==tasks and p['arms']==['v3'] and p['approved_ingress']['pinned_ipv4']=='86.53.207.207'
    assert read(D/'timing-plan.json')['sources']=={'v3':V} and read(D/'timing-plan.json')['policies']=={'v3':{'version':2,'stallThreshold':3}}
    for k in ['model_proxy.py','dispatch.py','spending.py','timing_ingress.py','budget-overlay/hld-new/relay-gpt-responses.mjs']:
        assert sha(D/k)==sha(T/k)
    b=read(D/'budget-profile.json')
    for k in ['task_limit_microcny','tools_per_task','requests_per_task','solver_seconds','input_ceiling_tokens','max_output_tokens']:
        assert b[k]==read(Q/'budget-profile.json')[k]==read(T/'budget-profile.json')[k],k
    assert len(b['jobs'])==2 and b['campaign_limit_microcny']==100000000
    rows=read(D/'claimed-pending.json')['rows']
    assert len(rows)==2 and [r['task'] for r in rows]==tasks and all(r['arm']=='v3' and r['state']=='pending' for r in rows)
    subprocess.run([D/'venv/bin/python','-B','-c',"""import campaign,os,json
from timing_binding import trial_pin
campaign.validate()
for r in json.load(open('claimed-pending.json'))['rows']:
 os.environ.update(TIMING_JOB=r['job'],PAIRED_TASK=r['task'])
 p=trial_pin()
 assert p['trialArm']=='v3' and p['monitorArm']=='monitor-off' and p['task']==r['task']
 assert p['policy']==json.load(open('budget-overlay/hld-new/'+p['file']))
"""],cwd=D,check=True)
    return dict(baseline=baseline,source=V,seal=sha(D/'ready.json'),control=sha(H/'tb.py'),directory=str(D),jobs=rows)
if __name__=='__main__':
    os.umask(0o077)
    with (H/'tb.lock').open('a') as guard:
        fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
        b=refs()
        if sys.argv[1]=='check' and not D.exists():stage(b)
        data=check(b)
        if sys.argv[1]=='check':
            if not (H/'tb-checked.json').exists():write(H/'tb-checked.json',data)
            assert data==read(H/'tb-checked.json')
            print('CHECKED',tasks,data['seal'])
        elif sys.argv[1]=='launch':
            assert data==read(H/'tb-checked.json')
            subprocess.run([D/'venv/bin/python','-B','dispatch.py','launch'],cwd=D,check=True,timeout=240)
            pin=read(D/'ingress-verified.json')
            assert not pin['fallback'] and pin['peer']=='86.53.207.207' and pin['origins'] and all(o['country']=='GB' for o in pin['origins'])
            write(H/'tb-started.json',pin)
