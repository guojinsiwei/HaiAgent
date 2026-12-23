"""Train-only inputs and independent checks for a new arm."""
import copy,json,sys,subprocess,os
from pathlib import Path
from engine import ROOT,check,read,digest,lines,save,make
from run61 import freeze,key
from stage82 import OLD
import guard81,forms82
from trace8 import trace
from combine81 import opening,verify_arm

def trials(log):
    trials=[e['trial'] for e in log if e['event']=='r7_prediction']
    check(len(trials)<=1,'duplicate trial')
    return trials[0] if trials else None

def from_frozen():
    plan=read('plan-g2.json')
    waves=[]
    for i in (1,2,3):
        rows=read(OLD/f'completed-train-{i}.json')
        wave={x['task']:x['action'] for x in plan['waves'][i-1]}
        check(len(rows)==len(wave)==8 and {r['task'] for r in rows}==set(wave),'training manifest')
        for r in rows:
            c=r['control'];b=r['candidate']
            d=plan['descriptors'][r['task']]
            check(r['split']==d['row']['split']=='train' and r['group']==d['row']['group']
                  and r['domain']==d['row']['benchmark'] and r['opening']==opening(d)
                  and b['action']==wave[r['task']] and c['action']=='continue','wrong task')
            for a in (c,b):
                f=Path(a['origin'])
                p=f/'audit' if a.get('source_attempt') else f/'child/audit'
                proof=read(p/'prefix-proof.json')
                score=read(p/'official.json')
                meter=read(p/'pair-transport.json')
                check(proof['verified'] and proof['state_sha256']==d['prefix']['state_sha']
                     and proof['prefix_sha256']==d['prefix']['sha'] and score==dict(id=r['task'],score=a['score'])
                     and meter['experiment']==proof['experiment']==a['experiment'] and meter['ok']
                     and a['tokens']==meter['tokens']+d['prefix']['tokens'] and not meter['unsettled'],'previous arm drift')
            b['trial']=trials(lines(next((Path(b['origin'])/'child/audit/kz').glob('*.jsonl'))))
        waves.append(rows)
    return waves

def seed():
    waves=from_frozen()
    rows=sum(waves,[])
    old=guard81.fit(rows)
    hints=forms82.fit(rows)
    check(old['rules']==read(OLD/'completed-g3.json')['rules'],'historical fit mismatch')
    return dict(round=0,training=digest(rows),rules=old['rules'],original_audit=old['audit'],
                realization=hints,backtest=forms82.prequential(waves))

def audit_new(case,tag):
    k=key(case);d=ROOT/'runs'/k
    z=read(d/'outcome.json')
    if z['status']!='scored':
        return dict(job=k,status='error',reason=z.get('reason'),action=case['policy']['r6']['r7']['arm'],
                    physical=z.get('physical',0),observed=False,features=None)
    b=verify_arm(d,case,tag)
    a=d/'child/audit'
    log=lines(next((a/'kz').glob('*.jsonl')))
    b['trial']=trials(log)
    if not b['delivered']:return b
    label='route-check-'+b['contextHash'][:12]
    wire=lines(a/'wire82.jsonl') if (a/'wire82.jsonl').exists() else []
    events=lines(a/'provider-events.jsonl')
    released={e['lease'] for e in events if e['event']=='release'}
    solver={e['lease'] for e in events if e['event']=='request' and e['role']=='solver'}
    seen=[x for x in wire if label in x['probeIds'] and x['lease'] in released&solver
          and x['experiment']==b['experiment'] and x['task']==case['task']]
    b['in_solver_request']=bool(seen)
    checks=[e for e in log if e['event']=='r82_check']
    b['checks']=[e['status'] for e in checks]
    b['attempted']=any(e['status']!='unrelated' for e in checks)
    if not b['observed']:return b
    dec=next(x for x in log if x['event']=='r7_decision')
    receipt,=[x for x in log if x['event']=='r7_observed']
    context=next(i for i,x in enumerate(log) if x['event']=='r7_delivered')
    records={x['evidence']['id']:x['evidence'] for x in log if x['event']=='outcome' and x.get('evidence')}
    chain=[records[e['id']] for e in checks]
    check(0<len(chain)<=5 and len({x['callId'] for x in chain})==len(chain) and
          all(e['number']==i and e['callId']==x['callId'] and e['revision']==dec['revision']
              and e['route']==dec['route'] and e['anchor']==dec['anchor']
              for i,(x,e) in enumerate(zip(chain,checks),1)),'check chain')
    at=next(i for i,e in enumerate(log) if e['event']=='outcome' and e['evidence']['id']==receipt['id'])
    check(at>context and not any(e['event']=='semantic_planner_started' for e in log[context:at]),'replanning')
    data=dict(trial=b['trial'],domain=case['domain'],route=dec['route'],scope=records[dec['anchor']]['after'],
              contextHash=b['contextHash'],observation=receipt['id'],callId=receipt['callId'],
              rows=chain,anchor=dec['anchor'])
    verified=json.loads(subprocess.check_output([str(ROOT/'assets/node/bin/node'),'witness82.mjs'],
                       input=json.dumps(data).encode(),timeout=45))
    check(verified==dict(match=receipt['match'],tag=label) and receipt['match']==b['checks'][-1],
          'receipt replay failed')
    # Only an explicit response label establishes direct acceptance. A file read
    # shows coverage. Both still require a grounded verdict to credit a reward.
    b['explicit']=receipt['match']=='labelled' and b['in_solver_request']
    b['match']=receipt['match']
    return b

def credited(rows):
    data=copy.deepcopy(rows)
    for r in data:
        b=r['candidate']
        if not (b.get('in_solver_request') and b.get('reviewed') and b.get('outcome') in ('support','refute')
                and (b.get('explicit') or b.get('followed'))):
            b['observed']=False
    return data

def update(rows,warm,previous):
    # One record per training pair, no double-counting old and fresh outcomes.
    check(all(r['split']=='train' for r in rows),'split')
    latest={r['task']:r for r in warm}
    for r in rows:
        if r['candidate']['status']=='scored':latest[r['task']]=r
    hints=forms82.fit(list(latest.values()))
    fit=guard81.fit(credited(rows))
    return dict(round=previous['round']+1,parent=digest(previous),training=digest(rows),
                realization=hints,**fit)
