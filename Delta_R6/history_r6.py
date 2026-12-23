"""Validate each accepted R5.2 training fork against the two physical audits."""
import json,subprocess
from collections import Counter
from engine import ROOT,read,save,digest,check
from learn_r6 import fit
from evaluate_r6 import evaluate
import train

ORIGIN=ROOT.parent/'delta-r52-train-20261215-r3p-fix'
ID='466195cb42f084104d3f80e91c008bb68a6a94ad53046e37df05858d2f61d5d1'
def snapshot():
    check(digest(read(ORIGIN/'campaign.json'))==ID,'R52 source campaign')
    locations={}
    for suffix in ['r1','r2','r3','r3p','r3p-fix']:
        base=ROOT.parent/('delta-r52-train-20261215-'+suffix)
        for pat in ['runs/*/*/outcome.json','repairs/*/outcome.json','recovery/*/outcome.json','continuing/*/outcome.json']:
            for f in base.glob(pat):
                if (f.parent.parent/'batch.json').exists() and read(f.parent.parent/'batch.json')['phase']!='train':continue
                x=read(f)
                if x.get('split')=='train' and x.get('status')=='matched':
                    locations[x['experiment'],x['task']]=f
    pool={r['id']:r for r in train.pool() if r['split']=='train'}
    hist=[x for d in ('swegym','appworld') for x in read(ORIGIN/(d+'-seed.json'))['history']]
    for f in sorted(ORIGIN.glob('runs/*/*/outcome.json')):
        if read(f.parent.parent/'batch.json')['phase']=='train': hist.append(read(f))
    rows=[];paths=[];versions=Counter()
    for x in hist:
        check(x['split']=='train' and pool[x['task']]['group']==x['group'],'group leakage')
        if x['status']!='matched':continue
        f=locations[x['experiment'],x['task']]
        check(read(f)==x,'outcome drift')
        a=f.parent/'parent/audit/tape.json'
        b=read(f.parent/'child/audit/prefix-proof.json')
        tape=read(a)
        check(b['verified'] and b['state']==tape['state'] and x['prefix']['state']==x['state']==tape['state']['decision_state']
              and x['prefix']['sha']==tape['prefix_sha256']==b['prefix_sha256']
              and x['prefix']['state_sha']==tape['state_sha256']==b['state_sha256']
              and b['experiment']==tape['experiment']==x['experiment'] and b['task']==tape['task']==x['task'],'fork mismatch')
        check(x['parent']['environment']==x['child']['environment'],'env')
        record={k:x[k] for k in ('task','group','domain','split','experiment','state','status')}
        record['path']=str(f.parent.relative_to(ROOT.parent))
        for arm in ('parent','child'):
            audit=f.parent/arm/'audit'
            r=x[arm]
            grade=read(audit/'official.json')
            check(grade['id']==x['task'] and grade['score']==r['score'],'official')
            check(r['tokens']==r['physical']+(x['prefix']['tokens'] if arm=='child' else 0),'usage')
            for v in r['versions']:
                versions[tuple(v.get(k) for k in ('returned','version','snapshot','fingerprint'))]+=v['count']
            with next((audit/'kz').glob('*.jsonl')).open() as log:
                decision=next(e for line in log if (e:=json.loads(line))['event']=='train_decision')
            check(decision['state']==x['state'] and decision['action']==r['policy'][x['state']],'actual intervention')
            record[arm]={k:r[k] for k in ('policy','tokens','score')}
        rows.append(record);paths.append(str(a))
    contexts=json.loads(subprocess.check_output([str(ROOT/'assets/node/bin/node'),'extract.mjs'],input=json.dumps(paths).encode()))
    check(len(rows)==len(contexts) and all(contexts),'missing plan')
    for r,c in zip(rows,contexts):r['context']=c
    return dict(rows=rows,history=digest(hist),versions=[dict(returned=k[0],version=k[1],snapshot=k[2],fingerprint=k[3],count=n) for k,n in versions.items()])
def report(data):
    p=fit(data['rows']);e=evaluate(data['rows'])
    print('FITTED',p['rules'],p['audit']['used'],data['versions'])
    print('LEAVE_GROUP_OUT',e['summary'])
    save('history-r6.json',data);save('policy-fit.json',p);save('group-eval.json',e)
if __name__=='__main__':report(snapshot())
