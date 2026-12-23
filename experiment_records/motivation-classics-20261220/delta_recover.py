"""Restart after mode drift. One API setting for all arms, no selection on performance."""
from delta_transport import *
import delta_pair as pair,delta_probes as probe,delta_full as full
import delta_transport as transport
import delta_pair_report as report
import functools,signal
from collections import Counter
B=DROOT/'confirmed'
H=ROOT/'HOLD'
marker='delta01-transport-backoff-v1'
stop=B/'STOP'
tasks=('pair2','proposals','full')
def stopped():return stop.exists() or H.exists()
def announce(phase,**kw):
    obj=dict(phase=phase,time=now(),pid=os.getpid(),**kw)
    save(B/'state.json',obj);log(B/'history.jsonl',obj)
    print(now(),phase,kw,flush=True)
def prepare():
    global prev, p
    p=mkplan()
    prev={x:read(DROOT/x/'design.json') for x in tasks}
    for x,r in prev.items():
        assert r['base_plan']==p['id']
        assert all(sha((ROOT/k).read_bytes())==v for k,v in r['files'].items())
        assert r['id']==sha(serial({k:v for k,v in r.items()if k!='id'}))
    for tag,m in zip(tasks,(pair,probe,full)):m.D=B/tag
    twins.p=pair.p=read(twins.D/'design.json')
    probe.p=p
    probe.states={(t,i):v for t in p['tasks']for i,v in probe.snapshot(t).items()}
    probe.previews={k:node_call('delta_prefix.mjs',s) for k,s in probe.states.items()}
    assert [dict(task=k[0],index=k[1],digest=sha(serial(s)),natural=probe.previews[k]['natural'],observations=probe.previews[k]['count'])for k,s in probe.states.items()]==prev['proposals']['spec']['states']
    full.ev=prev['full']['spec']['evaluator']
    assert all(sha((ROOT/'evaluator'/k).read_bytes())==v for k,v in full.ev.items())
    assert not list((DROOT/'full').rglob('solved.json'))
    assert all(full.material(full.checked(ITEMS[t])) for t in p['tasks'])
    assert len(p['tasks'])==30 and len(probe.states)==60 and len(prev['pair2']['spec']['jobs'])==288
    contract()
def drain():
    locks=[]
    for name in ['delta-pair2','delta-probes','delta-full']:
        while not stop.exists():
            try:locks.append(singleton(name));break
            except BlockingIOError:time.sleep(6)
    for pid in ['559525','561656']:
        proc=P('/proc')/pid/'cmdline'
        while proc.exists() and any(a in proc.read_bytes().split(b'\0') for a in [b'delta_alt.py',b'delta_sse.py']):
            time.sleep(3)
    if not stop.exists() and H.exists() and H.read_text().strip()==marker and not (B/'hold-receipt').exists():
        H.rename(B/'hold-receipt')
    return locks
def gated(cfg,i,tag):
    gate=B/'acceptance'/str(i)/tag
    if stopped():return False
    try:
        checkroute()
        j=next(j for j in prev['pair2']['spec']['jobs'] if j['arm']=='none')
        ctx,inp=pair.base(j)
        c=Client(gate/'choice','health',j['target'],cfg,cap=.26)
        v=c.ask(ctx,.3,0,'qualification_choice',64,retries=0)
        if len(v)>20:raise Fault('selector too long')
        t=p['tasks'][0]
        params=probe.states[t,0]
        c=Client(gate/'hot','health',t,cfg,cap=.26)
        c.ask(params['history'],1.2,0,'qualification_high',4096,retries=0)
        req=probe.previews[t,5]['request']
        prompt=[dict(role='system',content=req['system']),dict(role='user',content=serial(req['payload']).decode())]
        c=Client(gate/'plan','health',t,cfg,cap=.36)
        v=c.ask(prompt,.3,5,'qualification_plan',4096,retries=0)
        # Qualify only transport and usage. Never select on benchmark answers.
        q=node_call('delta_prefix.mjs',dict(**probe.states[t,5],reply=v))
        save(gate/'planner-status.json',dict(accepted=q['accepted']))
        c.ask(q['messages'],.3,5,'qualification_low',4096,retries=0)
        save(gate/'pass.json',dict(at=now(),config=cfg))
        return True
    except Exception as e:
        save(gate/'reject.json',dict(at=now(),error=redact(e)))
        print(now(),'protocol rejected',i,tag,redact(e),flush=True)
        return False
def bind(cfg):
    for tag,m in zip(tasks,(pair,probe,full)):
        old=prev[tag]
        files=[k for k in old['files'] if k not in ('delta_common.py','delta-lock.json','bank.py')]
        spec=dict(old['spec'],effective_config=cfg,source_design=old['id'],
          protocol='Same predeclared jobs, new matched cohort after provider mode failures. Pilot excluded. Frozen before solve. No change of model within cohort.')
        m.design=freeze('confirmed/'+tag,files+['delta_recover.py','delta_pair_report.py'],spec)
    full.plan=dict(p,id=full.design['id'],config=cfg)
    wire.EXP=EXP+'/delta01/confirmed'
def jobs(tag):
    if tag=='pair2':
        for j in pair.design['spec']['jobs']:
            if not (pair.D/j['target']/pair.method(j)/str(j['rep'])/'done.json').exists():yield j
    elif tag=='proposals':
        for t,i,b in sorted(probe.design['spec']['jobs'],key=lambda z:(p['tasks'].index(z[0]),z[2],z[1])):
            if not (probe.D/t/str(i)/str(b)/'done.json').exists():yield [t,i,b]
    else:
        for t in p['tasks']:
            if list((full.D/t).glob('attempt-*/official.json')):continue
            if len(list((full.D/t).glob('attempt-*/failed.json')))>=2:continue
            yield t
def wave(tag,width,i):
    fn={'pair2':pair.trial,'proposals':probe.trial,'full':full.trial}[tag]
    it=iter(jobs(tag));active={};counts=Counter()
    with cf.ThreadPoolExecutor(width)as pool:
        while True:
            with mutex:
                bad=(len(health)>=10 and not any(list(health)[-10:])) or (len(health)==20 and sum(health)<5)
            while not (bad or stopped()) and len(active)<width:
                j=next(it,None)
                if j is None:break
                active[pool.submit(fn,j)]=j
            if not active:break
            for f in cf.wait(active,return_when=cf.FIRST_COMPLETED).done:
                j=active.pop(f);err=f.exception()
                counts['error'if err else 'completed']+=1
                log(B/tag/'activity.jsonl',dict(at=now(),job=j,error=redact(err) if err else None,wave=i))
            save(B/tag/'status.json',dict(at=now(),counts=dict(counts),active=list(active.values()),wave=i))
def main():
    guard=singleton('delta-confirmed')
    prepare()
    if '--test' in sys.argv:
        print('verified offline',len(probe.states),flush=True);return
    announce('waiting_for_previous_workers')
    locks=drain()
    # Historical first. If that endpoint still forces reasoning, the dated
    # DeepSeek model must pass the same gate, including the five-turn prompt.
    candidates={'historical':p['config'],'dated':config(),'messages':dict(config(),path=MSG,extra={})}
    cfg=None
    if (B/'selected.json').exists():cfg=read(B/'selected.json')['config']
    for i in range(16):
        if stopped():break
        if (B/'acceptance'/str(i)).exists():continue
        if i:
            announce('cooldown',seconds=900,round=i)
            for _ in range(90):
                if stopped():break
                time.sleep(10)
        if stopped():break
        wire.EXP=EXP+'/delta01/confirmed/qualification'
        for tag,cand in candidates.items():
            if cfg and cfg!=cand:continue
            announce('qualifying',round=i,protocol=tag)
            if gated(cand,i,tag):
                cfg=cand
                if not (B/'selected.json').exists():save(B/'selected.json',dict(config=cfg,tag=tag,at=now(),qualification=i))
                break
        else:continue
        bind(cfg)
        health.clear()
        announce('running',round=i,setting=tag,counts={t:len(list(jobs(t))) for t in tasks})
        with cf.ThreadPoolExecutor(3)as pool:
            fs=[pool.submit(wave,t,w,i) for t,w in zip(tasks,(4,2,2))]
            for f in fs:f.result()
        if not any(list(jobs(t))for t in tasks):break
    announce('stopped' if stopped() else 'review',remaining={t:len(list(jobs(t))) for t in tasks} if cfg and hasattr(pair,'design') else 'no valid protocol')
if __name__=='__main__':main()

