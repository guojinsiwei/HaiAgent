"""Recompute sequence-level statistics on the redacted fetch.py snapshot."""
import collections,csv,json,gzip
from pathlib import Path
rows=[json.loads(l) for l in gzip.open('events.jsonl.gz')]
def write(name,data):
    with open(name+'.csv','w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(data[0]))
        w.writeheader();w.writerows(data)
def group(r):return 'replaced' if r['old'] else r['arm']
def pair(a):
    if a.get('executed') and a.get('nonempty') and a['status']!='error':
        return a['c'],a['o']
def segments(r):
    tr=r['trace'];ev=r['ev']
    actions=[x[2] for x in tr if x[1]=='act']
    assert actions==sorted(set(actions)) and all(i>=0 for i in actions)
    switches=[x for x in tr if x[1]=='switch']
    for i,x in enumerate(switches):
        end=switches[i+1][0] if i+1<len(switches) else float('inf')
        n,_,route,rev,trigger,reason,source=x
        assert source=='planner' and any(y[1:]==['plan',route,rev] for y in tr)
        chunk=[y for y in tr if n<y[0]<end and y[1]=='act']
        assert chunk and all(y[3]==route for y in chunk)
        ids=[y[2]for y in chunk if ev[y[2]].get('executed') and not ev[y[2]].get('blocked')
             and not (ev[y[2]]['tool'] in ('edit','write') and ev[y[2]].get('status')=='error')]
        assert ids
        prev={pair(t) for t in ev[:ids[0]] if pair(t)}
        flags=[pair(ev[k]) in prev for k in ids]
        a=ev[ids[0]]
        assert a.get('o')
        run=flags.index(False) if False in flags else len(flags)
        yield dict(job=r['job'],task=r['task'],cohort=group(r),revision=rev,route=route,trigger=trigger,
                   first_step=a['step'],first_tool=a['tool'],first_repeat=int(flags[0]),leading_repeat_actions=run,
                   prior_matching_steps=' '.join(str(t['step'])for t in ev[:ids[0]]if pair(a) and pair(t)==pair(a)),
                   next_different_step=ev[ids[run]]['step']if run<len(ids)else '',
                   actions=len(ids),first_three_repeated=int(run>=3)if len(ids)>=3 else '',reason=reason)
summary=[];switches=[]
for r in rows:
    tr=r['trace'];k=r.get('counters',{});calls=r['ev'];g=group(r)
    assert list(r['endpoint'])==['https://api-cn.relaycore.cn/v1/responses']
    assert r['reasoning']=={'low':r['provider']['request']}
    if not r['old']:
        assert r['model']=={'gpt-6.2-sol':r['provider']['request']}
        assert r['ident']=={"['gpt-6.2-sol', None, None, None]":r['provider']['request']}
    new=list(segments(r)) if g!='recuris' else []
    switches.extend(new)
    if g!='recuris':
        assert r['sessions']==1 and k['degraded']==0 and k['denied']==0
        assert not any(z.get('next') for z in calls) and not r['denied'] and not r['gates'].get('advisory_mode')
        assert not any(y[1]=='gate' and (not y[3] or y[5]) for y in tr)
        assert r['state'][0]['advisory'] is False
    summary.append(dict(group=g,batch=r['batch'],task=r['task'],job=r['job'],source=r['source'],guard=r['guard'],
         requests=r['provider']['request'],reasoning='low',model='gpt-6.2-sol',alias_only=r['ident'].get("['gpt-6.2-sol', None, None, None]",0),
         model_missing=r['ident'].get('[None, None, None, None]',0),truncated=len([a for a in calls if not a.get('o')]),
         planner_switches=len(new),first_repeat=sum(s['first_repeat']for s in new),
         native_repeat_flags=sum(x[1]=='exec' and x[3]for x in tr),
         gates=sum(r['gates'].values()),denied=k.get('denied',''),degraded=k.get('degraded',''),
         advisory_mode=r['gates'].get('advisory_mode',0),prelude=r['events'].get('semantic_prelude_gate',0)))
def blanks(r):
    if r['group']!='recuris': return r
    return {k:('' if k in ('planner_switches','first_repeat','native_repeat_flags','gates','denied','degraded','advisory_mode','prelude') else v) for k,v in r.items()}
write('jobs',[blanks(r) for r in summary]);write('switches',switches)
for g in ('delta_v4','recuris','replaced'):
    t=[r for r in summary if r['group']==g]
    print(g,len(t),{k:sum(r[k]for r in t)for k,v in t[0].items() if isinstance(v,int)})
    print('jobs with repeat flags',sum(r['native_repeat_flags']>0 for r in t),'jobs with switches',sum(r['planner_switches']>0 for r in t))
    sw=[r for r in switches if r['cohort']==g]
    print('first 3 repeated / eligible',sum(r['first_three_repeated']==1 for r in sw),sum(r['actions']>=3 for r in sw))
    for x in sw:
        if x['first_repeat']:print(x['task'][:40],x['first_step'],x['leading_repeat_actions'],x['next_different_step'])
