"""Real train images, captured model responses, no external model request."""
import tempfile,os,subprocess,json
from pathlib import Path
import engine,real_forks
from engine import ROOT,save,read,digest,check,host,launch,make,lines
from protocol_r6 import prepare,scenarios,fit
import train
def verify(r,item,learned,idx):
    row,policy,audit,p,x=prepare(r,item,learned,digest(learned))
    real_forks.tape=read(audit/'tape.json')['tape']
    tmp=Path(tempfile.mkdtemp(dir=ROOT,prefix='verify-r6-'))
    job=make(row,'child',digest(['offline',tmp.name,idx]),policy,p)
    out=tmp/'audit';out.mkdir()
    class Done(Exception):pass
    def case(spec):
        check(spec['image']==row['image_id'],'image')
        real_forks.run(job,spec,out,audit)
        raise Done
    try:host.evaluate(job,out,tmp/'scratch',case,manifest=ROOT/'all.json',**launch.META)
    except Done:pass
    proof=read(out/'prefix-proof.json')
    check(proof['verified'] and proof['origin']==policy['r6']['origin'] and
          proof['state_sha256']==p['state_sha'] and proof['first_paid_logical']==len(real_forks.tape)+1,'proof')
    ev=lines(next((out/'kz').glob('*.jsonl')))
    t,=[e for e in ev if e['event']=='train_decision']
    check(t['context']==r['context'] and t['action']==policy[r['state']] and
          t['review']==item['review'] and t['mode']==item['mode'],'behavior')
    print('REPLAY_OK',row['id'],t['action'],t['mode'],t['review'],tmp.name,flush=True)
    return dict(task=row['id'],mode=t['mode'],action=t['action'],context=t['context'],review=t['review'],path=tmp.name,physical=0)
def main():
    os.umask(0o077);engine.setup()
    data=read('history-r6.json')
    rows=data['rows'];lookup={r['task']:r for r in rows}
    learned=fit(rows);items,reviews=scenarios(rows)
    print('PLAN',items,reviews,flush=True)
    check(0<len(items)<=7,'unexpected scope')
    trial=items.copy()
    for item in items:
        if item['mode']=='control':
            trial.append(dict(item,mode='learned'))
    checks=[]
    for i,item in enumerate(trial):
        checks.append(verify(lookup[item['task']],item,learned,i))
    save('replayed.json',dict(source=engine.SOURCE,history=digest(data),items=items,checks=checks,
         policy=learned['rules'],review_support=reviews,config=digest(train.inputs())))
if __name__=='__main__':main()
