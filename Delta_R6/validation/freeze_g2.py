"""Pin generation two and run without training or rescoring the previous campaign."""
import json,sys,os,subprocess,hashlib
from pathlib import Path
from collections import Counter
from engine import ROOT,check,save,read,lines,digest,prefix_info,NATIVE,SOURCE
from history_r6 import ORIGIN,ID
from learn_r6 import predict
import train
R6=ROOT.parent/'delta-r6-20261216'
GEN='46d544bdc5d67bd8c00a5cfba8887b0821c6f5e6295f2606e15f233863b6d0fa'
OLD='2efff98432a60382b286f2bd14a326a1f7e3ad88525dac3aa2518faf2bc2ad9b'
TRAIN='729174ebfa480f1658fa1f20bea5cb5bf7c85cf6097cb5f6deab24413004c1e6'
def filehash(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def stage():
    check(ROOT.name=='delta-r6-g2-validation-20261216' and ROOT==Path.cwd() and not (ROOT/'campaign.json').exists(),'separate root')
    check(digest(read(R6/'campaign.json'))==TRAIN and read(R6/'progress.json')['status']=='complete','training campaign')
    check(digest(read('generation-2.json'))==digest(read(R6/'generation-2.json'))==GEN,'frozen model')
    inputs=train.inputs()
    for filename in ('freeze_g2.py','report.py','preflight_g2.py','launch_g2.py'):
        inputs['hashes'].pop(filename,None)
    check(read(R6/'campaign.json')['inputs']==digest(inputs),'changed runtime')
    check(SOURCE==digest({p.name:filehash(p) for p in ROOT.glob('frozen_delta/*.mjs')}),'sources')
    path=ROOT/'pair-loader.mjs'
    text=path.read_text()
    check(text.count("split!=='train'")==1 and text.count("['control','transfer','learned'].includes(p.mode)")==1,'loader')
    # Only the validation adapter changes. A scheduled child always needs its bound origin.
    text=text.replace("split!=='train'","split!=='validation'").replace(
       "!['control','transfer','learned'].includes(p.mode)","p.mode!=='validation'||p.generation!=='"+GEN+"'")
    text=text.replace("if(keys==='rival,solo')return true;","if(keys==='rival,solo')return split==='validation'&&arm==='parent'&&policy.rival==='native'&&policy.solo==='native';")
    path.write_text(text)
    subprocess.run(['assets/node/bin/node','--check',str(path)],check=True)
    print('Frozen solver',SOURCE,'adapter',filehash(path))
def branches(path,y,arm):
    a=path/arm/'audit';v=y[arm]
    grade=read(a/'official.json');identity=read(a/'pair-identity.json');cost=read(a/'pair-transport.json')
    check(grade['id']==y['task'] and grade['score']==v['score'] and grade['score'] in [0,1],'score')
    check(identity['experiment']==y['experiment'] and identity['source']==OLD and identity['policy']==v['policy']
          and identity['arm']==arm and identity['task']==y['task'],'identity')
    check(cost['ok'] and not cost.get('unsettled') and cost['tokens']==v['physical'] and
          v['tokens']==v['physical']+(y['prefix']['tokens'] if arm=='child' else 0),'usage')
    with next((a/'kz').glob('*.jsonl')).open() as f:
        event=next(e for line in f if (e:=json.loads(line))['event']=='train_decision')
    check(event['state']==y['state'] and event['action']==v['policy'][y['state']],'wrong branch')
    if arm=='child':
        proof=read(a/'prefix-proof.json')
        check(proof['verified'] and proof['experiment']==y['experiment'] and proof['task']==y['task'] and
              proof['prefix_sha256']==y['prefix']['sha'] and proof['state_sha256']==y['prefix']['state_sha']
              and y['child']['environment']==y['parent']['environment'],'old fork mismatch')
    return {k:v[k] for k in ['tokens','score','versions']}

def choose(items):
    paths=[str(p/'parent/audit/tape.json') for p,_,_ in items]
    ctxs=json.loads(subprocess.check_output(['assets/node/bin/node','extract.mjs'],input=json.dumps(paths).encode()))
    policy=read('generation-2.json')['policy']
    cases=[];examples=[]
    for (p,b,x),ctx in zip(items,ctxs,strict=True):
        row=b['rows'][0];d=row['benchmark'];task=row['id']
        prefix=prefix_info(p/'parent/audit')
        tape=read(p/'parent/audit/tape.json')
        check(tape['experiment']==x['experiment'] and tape['task']==task and prefix.get('state') in ('solo','rival'),'tape')
        st=prefix['state']
        action=predict(policy,d,st,ctx)
        support=read(R6/'campaign.json')['review_support'][d]
        review=len(set(support)-{row['group']})>=3
        rules=[z for z in policy['rules'] if z['domain']==d and z['state']==st]
        origin=dict(experiment=x['experiment'],prefix_sha256=prefix['sha'],state_sha256=prefix['state_sha'])
        program=dict(mode='validation',state=st,context=ctx,expected=action,generation=GEN,rules=rules,review=review,origin=origin)
        examples.append(dict(domain=d,program=program))
        c=dict(task=task,domain=d,row=row,batch=p.parent.name,path=str(p),prefix=prefix,action=action,review=review,
               policy={**NATIVE,st:action,'r6':program},source='missing',status='missing',physical=0,requested=0)
        if 'parent' not in x:
            check(not (p/'parent/audit/official.json').exists(),'unexpected missing score')
            c['reason']='no official parent score'
            with next((p/'parent/audit/kz').glob('*.jsonl')).open() as h:
                if any(e['event']=='budget_exhausted' and e.get('usage',{}).get('requests')==400 for e in map(json.loads,h)):
                    c['reason']='native exhausted 400 requests, no official score'
            cases.append(c);continue
        check(x['parent']['policy']==NATIVE and x['prefix']==prefix and x['state']==st,'history prefix')
        c.update(native=branches(p,x,'parent'),environment=x['parent']['environment'])
        if not review and action=='native':
            c.update(source='reuse_native',status='scored',candidate=c['native'])
        elif not review and x['status']=='matched' and x['child']['policy'][st]==action:
            c.update(source='reuse_contrast',status='scored',candidate=branches(p,x,'child'))
        else:c.update(source='fresh',status='pending')
        cases.append(c)
    script="""import {readFileSync} from 'node:fs';
import {r6Choose} from './frozen_delta/decision.mjs';
for(const {domain,program:p} of JSON.parse(readFileSync(0,'utf8'))){
 if(r6Choose(p.rules,domain,p.state,p.context)!==p.expected)throw Error('prediction drift');
}"""
    subprocess.run(['assets/node/bin/node','--input-type=module','-e',script],input=json.dumps(examples).encode(),check=True)
    return cases

def frozen_cases():
    check(digest(read(ORIGIN/'campaign.json'))==ID and read(ORIGIN/'progress.json')['status']=='complete','origin')
    check(digest(read('generation-2.json'))==GEN,'generation')
    pool=train.pool()
    excluded={r['group'] for r in pool if r['split']=='train'}|{r['group'] for r in read(R6/'history-r6.json')['rows']}
    validation={r['id']:r for r in train.available(pool) if r['split']=='validation'}
    items=[]
    for f in sorted(ORIGIN.glob('runs/*/batch.json')):
        b=read(f)
        if b['phase']!='validation':continue
        row,=b['rows'];task=row['id']
        check(b['experiment']==ID and row==validation[task] and row['group'] not in excluded,'split leakage')
        p=f.parent/digest(task)[:16];x=read(p/'outcome.json')
        check(x['experiment']==digest(b) and x['split']=='validation' and x['task']==task and x['group']==row['group'],'batch')
        items.append((p,b,x))
    check(len(items)==len(validation)==30 and len({x['task'] for _,_,x in items})==30,'pool mismatch')
    return choose(items)
if __name__=='__main__':
    os.umask(0o077)
    if sys.argv[1:]==['stage']:stage()
    cases=frozen_cases()
    train.locked(ROOT/'plan-g2.json',dict(generation=GEN,training=TRAIN,validation=ID,source=SOURCE,cases=cases))
    print(Counter((x['domain'],x['source'],x['action'],x['review']) for x in cases))
