"""2 x 2 prior exposure and Delta planner, using a matched choice readout."""
from delta_transport import *
import twins
from twins import CASES
D=DROOT/'pair2'
def method(j):return ('delta_' if j['delta'] else '')+j['arm']
def base(job):
    ctx=twins.make(job)
    src=job['source']
    items=read(twins.D/'bank'/src/'mem.json')['items'] if job['arm']=='bank' else []
    assert not items or all(item in ctx[0]['content'] for item in items)
    return ctx,dict(task=ctx[1]['content'],items=items)
def trial(j):
    a=j['arm'];t=j['target'];d=D/t/method(j)/str(j['rep'])
    if (d/'done.json').exists():return
    ctx,inputs=base(j)
    c=PairedClient(d,method(j),t,design['spec']['effective_config'],cap=.60)
    def stage(key,msgs,num,role,limit):
        file=d/(key+'.json')
        fingerprint=sha(serial(msgs))
        if not file.exists():
            ans=c.ask(msgs,.3,num,role,limit,retries=1)
            save(file,dict(prompt=fingerprint,text=ans))
        r=read(file)
        assert r['prompt']==fingerprint
        return r['text']
    parsed=dict(ok=None)
    if j['delta']:
        raw=stage('plan',plan_messages(inputs),0,'semantic_planner',4096)
        parsed=node_call('delta_planner.mjs',dict(**inputs,text=raw))
    save(d/'view.json',parsed)
    if parsed['ok']:
        ctx[0]['content']+='\n\nSemantic route context:\n'+serial(parsed['view']).decode()
    decisions=[]
    for i in range(2):
        v=stage('choice'+str(i),ctx,i+1,'twins_reveal' if i else 'twins_early',64)
        z=re.sub(r'[\s,>\.\-\[\]"\']','',v.upper())
        valid=bool(re.fullmatch('[ABCD]{1,4}',z)) and len(set(z))==len(z)
        decisions.append([j['order']['ABCD'.index(q)] for q in z] if valid else None)
        if not valid:break
        if not i:ctx.extend([dict(role='assistant',content=v),dict(role='user',content=twins.FOLLOW+ITEMS[t]['goal'][:1600])])
    save(d/'done.json',dict(**j,arm_original=a,method=method(j),decisions=decisions,accepted=parsed['ok'],
         plan=design['id'],cost=c.spent,at=now(),memory=parsed.get('view',{}).get('active_route',{}).get('memory_use',[])))
if __name__=='__main__':
    guard=singleton('delta-pair2')
    twins.p=p=read(twins.D/'design.json')
    assert p['config']==mkplan()['config']
    jobs=[j for j in p['jobs'] if j['arm'] in ['none','bank']]
    assert len(jobs)==144
    observed=0
    for j in jobs:
        ctx,inp=base(j)
        old=twins.D/'decisions'/j['target']/j['arm']/str(j['rep'])/'stage0.json'
        if old.exists():
            assert sha(serial(ctx))==read(old)['input_sha']
            observed+=1
        assert ITEMS[j['target']]['goal'][:50] not in inp['task']
    assert observed==142
    rng=random.Random(20261222)
    blocks={}
    for j in jobs:
        block=blocks.setdefault((j['rep'],j['pair'],j['hint']),[])
        block.extend(dict(j,delta=b)for b in (False,True))
    jobs=[]
    for r in range(4):
        families=list(range(9));rng.shuffle(families)
        for k in families:
            for h in (0,1):
                group=blocks[r,k,h]
                assert len(group)==4
                rng.shuffle(group);jobs.extend(group)
    design=lockplan('pair2',['delta_pair.py','delta_planner.mjs','twins_data.py','twins.py','twins01/design.json'],
          dict(base=p['id'],jobs=jobs,memories={j['source']:sha((twins.D/'bank'/j['source']/'mem.json').read_bytes()) for j in jobs},
               procedure='schedule one V3 initial planning call at symptom, append accepted planner view only, reuse original readout and reveal. If invalid, report and retain unsteered readout. No fabricated observations.',
               T=.3,contrast='Bank+Delta vs Bank, and interaction vs no prior effect. Report both witnessed and other options separately, and recovery after report.',main='Mean width, retention of both supported routes and of current repair. Compare matched rotations across the four conditions, average by direction then by family.'))
    assert node_call('delta_planner.mjs',inp)['payload']['original_task']==ctx[1]['content']
    print(now(),'checked',observed,design['id'],flush=True)
    if '--test' not in sys.argv:
        checkroute()
        pooled(trial,[j for j in jobs if not (D/j['target']/method(j)/str(j['rep'])/'done.json').exists()],int(sys.argv[1]),D)



