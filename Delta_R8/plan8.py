"""Freeze groups, opening states and balanced assignment before any paid job."""
from pathlib import Path
import json, subprocess, os, random
import pool8, train
from engine import ROOT, read, check, digest, prefix_info, NATIVE, gate, SOURCE
from run61 import LIMITS, freeze, offline, GEN
from run7 import held
from freeze_g2 import R6
from protocol_r6 import anchor

BASE=ROOT.parent/'delta-r71-20261216'
INIT=dict(round=0,rules=[],parent=None)

def ready():
    ref=read(BASE/'campaign.json')
    check(digest(ref)==read('origin8.json')['campaign'] and all(ref[k]==v for k,v in LIMITS.items()),'R7.1 settings')
    check((gate.PEER,gate.ENDPOINT,gate.MODEL)==tuple(LIMITS[k] for k in ('peer','endpoint','model')),'endpoint')
    check(not held() and not (BASE/'HOLD').exists() and not read(BASE/'progress.json')['active'],'hold')
    check(digest(read('history-r6.json'))==read(R6/'campaign.json')['history'],'training history')

def prepare():
    ready()
    p=pool8.build(ROOT)
    manifest={x['id']:x for x in train.available(train.pool())}
    descriptors={}
    for d in pool8.DOMAINS:
        rows=[r for r in p['train'] if r['domain']==d][:12]
        val=[r for r in p['validation'] if r['benchmark']==d][:4]
        check(len(rows)==12 and len(val)==4,'size')
        for r in rows:
            a,prefix,x=anchor(r)
            descriptors[r['task']]=dict(path=str(a.parent.parent),prefix=prefix,
                 experiment=x['experiment'],environment=x['parent']['environment'],row=manifest[r['task']])
        for row in val:
            path=Path(p['validation_paths'][row['id']])
            a=path/'parent/audit'
            check(path.resolve()==path and path.is_relative_to(ROOT.parent/'delta-r52-train-20261215-r3p-fix'),'origin')
            job=read(path/'parent/job.json')
            prefix=prefix_info(a)
            env=read(path/'parent/result.json')['environment']
            descriptors[row['id']]=dict(path=str(path),prefix=prefix,
                 experiment=job['experiment'],environment=env,row=row)
    files=[r['path']+'/parent/audit/tape.json' for r in descriptors.values()]
    contexts=json.loads(subprocess.check_output([str(ROOT/'assets/node/bin/node'),'extract.mjs'],
                                               input=json.dumps(files).encode()))
    for (task,r),ctx,f in zip(descriptors.items(),contexts,files,strict=True):
        tape=read(f)
        check(tape['task']==task and tape['experiment']==r['experiment'] and tape['arm']=='parent','tape')
        r['context']=ctx
    training=[r for r in descriptors.values() if r['row']['split']=='train']
    validation=[r for r in descriptors.values() if r['row']['split']=='validation']
    check(len(descriptors)==32 and not {x['row']['group'] for x in training}&{x['row']['group'] for x in validation},'overlap')
    check(all(descriptors[r['task']]['context']==r['context'] for r in p['train'] if r['task'] in descriptors),'context')
    # Block by domain and round. Training score and the prior candidate cannot change assignment.
    rng=random.Random('r8/fixed-design/1')
    waves=[]
    for i in range(3):
        sets=[]
        for d in pool8.DOMAINS:
            tasks=[r['row']['id'] for r in training if r['row']['benchmark']==d][i*4:i*4+4]
            options=['contrast','deepen']*2
            rng.shuffle(options)
            sets.append(list(zip(tasks,options)))
        waves.append([dict(task=t,action=b) for items in zip(*sets) for t,b in items])
    return freeze('plan-g2.json',dict(generation=GEN,source=SOURCE,waves=waves,descriptors=descriptors,
        validation=[r['row']['id'] for r in validation],selection=p['audit']))

def case(desc,arm,model,role):
    row=desc['row']
    d=row['benchmark']
    p=desc['prefix']
    rule=dict(domain=d,at='context',arm=arm,generation=digest(model),
              rules=[r for r in model['rules'] if r['domain']==d])
    program=dict(mode=row['split'],state=p['state'],context=desc['context'],expected='native',
        generation=GEN,rules=[],origin=dict(experiment=desc['experiment'],prefix_sha256=p['sha'],
        state_sha256=p['state_sha']),review=False,reviewKinds=[],reviewPolicy=digest(rule),r7=rule)
    return dict(task=row['id'],domain=d,row=row,path=desc['path'],prefix=p,action='native',slot=role,
        policy={**NATIVE,'r6':program},review=False,source='fresh',status='pending',physical=0,
        requested=0,environment=desc['environment'])

def training(plan,i,model):
    result=[]
    for n,item in enumerate(plan['waves'][i]):
        desc=plan['descriptors'][item['task']]
        pair=[case(desc,'continue',model,'control'),case(desc,item['action'],model,'candidate')]
        if (n//2+n+i)%2:pair.reverse()
        result.extend(pair)
    return result

if __name__=='__main__':
    os.umask(0o077)
    check(not (ROOT/'campaign.json').exists(),'started')
    plan=prepare()
    cases=training(plan,0,INIT)
    print('PLAN',len(plan['descriptors']),digest(plan),flush=True)
    verified=offline(cases)
    check(len(verified)==len(cases),'preflight')
    print('READY',len(verified),flush=True)
