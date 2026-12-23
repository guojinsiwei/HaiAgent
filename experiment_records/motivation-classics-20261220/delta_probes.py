"""Resample commands on the common on-wire prefixes. No action is replayed in a shell."""
from delta_transport import *
from analyze import command
from probes import _primary, ARMS
import itertools
D=DROOT/'proposals'
conditions=['fixed','ead','delta','delta_ead']
def snapshot(t):
    folders={a:solved(a,t) for a in ARMS}
    old,_=_primary(t,p,folders)
    events=[r for r in map(json.loads,(folders['fixed']/'events.jsonl').read_bytes().splitlines()) if r['type']=='tool']
    out={}
    for ix in (0,5):
        if ('fixed',ix) not in old:continue
        ctx=old['fixed',ix][0]
        assert len(ctx)==2+2*ix
        steps=[]
        for r in events:
            if r['index']>=ix:continue
            z=2+2*r['index']
            assert ctx[z]['role']=='assistant' and ctx[z+1]['role']=='user'
            receipt=ctx[z+1]['content']
            assert r['command'].strip()==command(ctx[z]['content'])
            visible=r['output'] if r['output'] in receipt else receipt+'\n[truncated]'
            steps.append(dict(command=r['command'],output=visible,returncode=r['returncode']))
        params=dict(task=ITEMS[t]['goal'],history=ctx,steps=steps,scheduled=ix==5)
        out[ix]=params
    return out
def trial(z):
    task,ix,draw=z
    d=D/task/str(ix)/str(draw)
    if (d/'done.json').exists():return
    params=states[task,ix]
    base=params['history']; res=previews[task,ix]
    order=list(conditions)
    random.Random(sha(serial(z))).shuffle(order)
    meta=dict(task=task,index=ix,draw=draw,plan=design['id'],history_sha=sha(serial(base)),order=order,
        native=res['natural'],count=res['count'],scheduled=params['scheduled'],accepted=None)
    cfg=design['spec']['effective_config']
    def ask(a,msg,temp,role):
        file=d/a/(role+'.json')
        h=sha(serial(msg))
        if not file.exists():
            client=PairedClient(d/a,a,task,cfg,cap=1.40)
            ans=client.ask(msg,temp,ix,role,4096,retries=1)
            save(file,dict(text=ans,messages_sha=h,T=temp,at=now()))
        r=read(file)
        assert (r['messages_sha'],r['T'])==(h,temp)
        return r['text']
    # One draw of a planner per matched pair of Delta sampling temperatures.
    if res['request']:
        req=res['request']
        msgs=[dict(role='system',content=req['system']),dict(role='user',content=serial(req['payload']).decode())]
        raw=ask('delta_shared',msgs,.3,'semantic_planner')
        res=node_call('delta_prefix.mjs',dict(**params,reply=raw))
        meta.update(accepted=res['accepted'],phase=res['phase'],active=res['active'])
        save(d/'planner.json',dict(**meta,events=res['events']))
    for a in order:
        m=res['messages'] if a.startswith('delta') else base
        temp=temperature('ead' if a.endswith('ead') else 'fixed',ix)
        q=ask(a,m,temp,'probe')
        if not (d/a/'choice.json').exists():
            save(d/a/'choice.json',dict(command=command(q),blind=uuid.uuid4().hex,arm=a,T=temp,**meta))
    save(d/'done.json',dict(**meta,at=now()))
if __name__=='__main__':
    guard=singleton('delta-probes')
    p=mkplan()
    states={(t,i):v for t in p['tasks'] for i,v in snapshot(t).items()}
    previews={k:node_call('delta_prefix.mjs',s)for k,s in states.items()}
    assert all((v['request'] is not None)==(k[1]==5) for k,v in previews.items())
    jobs=[[t,i,b] for t in p['tasks'] for i in [5,0] if (t,i) in states for b in range(4)]
    design=lockplan('proposals',['delta_probes.py','probes.py','delta_prefix.mjs','delta_driver.mjs','analyze.py'],
        dict(jobs=jobs,arms=conditions,states=[dict(task=k[0],index=k[1],digest=sha(serial(s)),natural=previews[k]['natural'],observations=previews[k]['count']) for k,s in states.items()],
        diagnostic='Opening: native reconnaissance. After five calls: schedule V3 once if not due naturally; compare same history. No tool action executed. Independent plan per draw, shared by the two Delta temperatures. Compare command uniqueness and blinded investigation directions separately, over equal valid draws per state.',
        temperatures=p['schedule'],planner=.3))
    print(now(),'checked',len(jobs),'draws',len(states),'states',sum(v['natural']for v in previews.values()),'natural',design['id'],flush=True)
    if '--test' not in sys.argv:
        checkroute()
        pooled(trial,[z for z in jobs if not (D/z[0]/str(z[1])/str(z[2])/'done.json').is_file()],int(sys.argv[1]),D)

