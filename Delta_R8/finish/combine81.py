"""Read audited receipts from their actual roots. Each assigned arm enters exactly once."""
from collections import Counter,defaultdict
from pathlib import Path
import budget81,guard81,learn8,validation8,train
from trace8 import trace
from run81 import ROOT,PARENT,key,read,digest,check,lines,freeze,refit,plan8
from handoff81 import REPAIR
from repairjobs81 import targets,ownership

def opening(case):
    p=case['prefix']
    return digest([p['sha'],p['state_sha'],case['environment']])

def verify_arm(folder,case,tag):
    """Read the result without rerunning a command, solver or grader."""
    check(read(folder/'source.json')==dict(campaign=tag,case=case),'wrong case')
    z=read(folder/'outcome.json')
    check(all(z[k]==case[k] for k in ('task','slot','domain','policy','prefix','environment','row'))
          and z['experiment']==digest([tag,case['task'],case['policy']]),'arm mismatch')
    a=folder/'child/audit'
    check(z['status']=='scored','unscored '+str(folder))
    score=read(a/'official.json'); t=read(a/'pair-transport.json')
    p=read(a/'prefix-proof.json')
    job=read(folder/'child/job.json')
    check(job['experiment']==z['experiment']==p['experiment']==t['experiment'] and
          job['task']==t['task']==score['id']==z['task'] and job['policyId']==digest(z['policy']) and
          p['verified'] and p['prefix_sha256']==z['prefix']['sha'] and
          p['state_sha256']==z['prefix']['state_sha'],'wrong origin')
    check(read(folder/'child/result.json')['environment']==case['environment'] and
          score['score']==z['candidate']['score'] and t['ok'] and not t.get('unsettled') and
          t['versions']==z['candidate']['versions'] and z['physical']==t['tokens'] and
          t['tokens']+job['prefix_tokens']==z['candidate']['tokens'] and
          t['requests']+job['prefix_requests']<=400,'receipt mismatch')
    log=lines(next((a/'kz').glob('*.jsonl')))
    cfg=z['policy']['r6']['r7']
    obs=trace(cfg,log)
    obs['followed']=guard81.follow_through(log,obs)
    if cfg['arm']=='learned' and obs['features']:
        check(obs['actual']==learn8.choose(cfg,case['domain'],obs['features'])['action'],'learned policy mismatch')
    return dict(status='scored',job=key(case),origin=str(folder),experiment=z['experiment'],
        action=cfg['arm'],physical=z['physical'],**z['candidate'],**obs)

def collect(require_full=False):
    p=ownership()
    check(not p['active'] and p['status']=='held','wait for parent drain')
    cases,_=targets()
    repair=read('repair-training-cases.json')
    check(repair['cases']==cases,'replacement drift')
    plan=read('plan-g2.json')
    grade=read('mypy-official.json')
    check(grade==budget81.verified_grade(),'grade drift')
    waves=[]; seen=set()
    for i in range(1,4):
        batch=read(PARENT/f'train-{i}-cases.json')
        check(len(batch['cases'])==16,'wave size')
        expected={e['task']:e['action'] for e in plan['waves'][i-1]}
        index={}
        for c in batch['cases']:
            k=key(c);task=c['task'];desc=plan['descriptors'][task]
            check(task in expected and c['row']==desc['row'] and c['row']['split']=='train'
                  and c['prefix']==desc['prefix'] and c['environment']==desc['environment'],'split')
            row=dict(task=task,group=c['row']['group'],domain=c['domain'],split='train',opening=opening(c))
            r=index.setdefault(task,dict(row))
            check(all(r[b]==v for b,v in row.items()) and c['slot'] not in r and k not in seen,'duplicate')
            seen.add(k)
            if k==budget81.ID:
                check(c['slot']=='control','grade slot')
                arm=dict(grade,origin=str(budget81.DEST/grade['folder']))
            elif k in REPAIR:
                check(c in cases,'different assignment')
                folder=ROOT/'runs'/k
                if not (folder/'outcome.json').exists() or read(folder/'outcome.json')['status']!='scored':
                    check(not require_full,'missing '+task)
                    arm=dict(status='pending',job=k,action=c['policy']['r6']['r7']['arm'])
                else:
                    arm=verify_arm(folder,c,repair['tag'])
            else:
                arm=verify_arm(PARENT/'runs'/k,c,batch['tag'])
            check(arm['action']==('continue' if c['slot']=='control' else expected[task]),'assignment drift')
            r[c['slot']]=arm
        check(len(index)==8 and all('control' in r and 'candidate' in r for r in index.values()),'unpaired design')
        waves.append(list(index.values()))
    check(len(seen)==48 and set(REPAIR)|{budget81.ID}<=seen,'different cohort')
    return waves

def summary(rows):
    out={}
    for d in ('all','appworld','swegym'):
        cohort=[r for r in rows if d=='all' or r['domain']==d]
        out[d]=validation8._compare(cohort,'control','candidate')
        out[d]['assigned']=len(cohort)
    out['unscored']=[r['task'] for r in rows if not learn8._complete(r)]
    return out

def fit_full(waves):
    previous=plan8.INIT; history=[]
    for i,rows in enumerate(waves,1):
        check(len(rows)==8 and all(learn8._complete(r) for r in rows),'incomplete training')
        freeze(f'completed-train-{i}.json',rows)
        model=refit(history,previous,rows)
        model['evaluation']='retrospective_after_repair'
        previous=freeze(f'completed-g{i}.json',model)
        history.extend(rows)
    report=summary(history)
    check(report['all']['matched']==24 and previous['audit']['paired']==24,'training count')
    freeze('training-results.json',report)
    return previous

if __name__=='__main__':
    waves=collect()
    stats=summary(sum(waves,[]))
    print(stats)
    print('linked',Counter(guard81.path(r['candidate']) for r in sum(waves,[]) if learn8._complete(r)))
