"""Test the frozen child in its real isolated image. Upstream access disabled."""
from concurrent.futures import ProcessPoolExecutor,as_completed
import json,os,time,tempfile,traceback,sys
from pathlib import Path
import engine,real_forks
from engine import ROOT,check,save,read,lines,digest,make,host,launch
from freeze_g2 import GEN,filehash
from report import report

def key(c):return digest(c['task'])[:16]
def signature():
    return digest([filehash(ROOT/p) for p in ['plan-g2.json','generation-2.json','pair-loader.mjs','adapter.py',
         'prefix.mjs','scout.mjs','preflight_g2.py','real_forks.py','engine.py','frozen_delta/decision.mjs','frozen_delta/full-integration.mjs']])
def verify(c):
    outdir=ROOT/'preflight'/key(c)
    outdir.mkdir(parents=True,exist_ok=True)
    d=Path(tempfile.mkdtemp(dir=outdir,prefix='offline-'))
    a=d/'audit';a.mkdir()
    parent=Path(c['path'])/'parent/audit'
    job=make(c['row'],'child',digest(['mock',d.name,c['task'],GEN]),c['policy'],c['prefix'])
    data=dict(task=c['task'],generation=GEN,signature=signature(),paid=0,folder=str(d),ok=False)
    real_forks.tape=read(parent/'tape.json')['tape']
    class End(Exception):pass
    def run(spec):
        check(spec['image']==c['row']['image_id'],'image mismatch')
        real_forks.run(job,spec,a,parent)
        raise End
    try:
        try:host.evaluate(job,a,d/'scratch',run,manifest=ROOT/'all.json',**launch.META)
        except End:pass
        proof=read(a/'prefix-proof.json')
        check(proof['verified'] and proof['origin']==c['policy']['r6']['origin'] and
          proof['state_sha256']==c['prefix']['state_sha'] and proof['first_paid_logical']==len(real_forks.tape)+1,'fork')
        t,=[e for e in lines(next((a/'kz').glob('*.jsonl'))) if e['event']=='train_decision']
        check(t['context']==c['policy']['r6']['context'] and t['action']==c['action'] and
              t['review']==c['review'] and t['mode']=='validation' and t['generation']==GEN,'decision')
        data.update(ok=True,action=t['action'],state=t['state'],review=t['review'],verified=proof['verified'])
    except Exception as e:
        (d/'error.log').write_text(traceback.format_exc())
        data.update(reason=read(a/'prefix-error.json')['reason'] if (a/'prefix-error.json').exists() else type(e).__name__)
    save(d/'receipt.json',data);save(outdir/'result.json',data)
    return data

def main():
    os.umask(0o077)
    plan=read('plan-g2.json');check(plan['generation']==GEN and not (ROOT/'campaign.json').exists(),'not staged')
    rows=plan['cases'];save('before.json',report(rows))
    todo=[]
    for c in rows:
        f=ROOT/'preflight'/key(c)/'result.json'
        if f.is_file() and read(f)['signature']==signature() and read(f)['ok']:continue
        if c['source']!='missing':todo.append(c)
    todo.sort(key=lambda c:(not c['task'].endswith('13800'),c['source']!='fresh',c['action']=='native'))
    with ProcessPoolExecutor(6,initializer=engine.setup) as ex:
        for f in as_completed([ex.submit(verify,c) for c in todo]):
            r=f.result()
            print('CHECK',r['task'],r['ok'],r.get('reason',''),flush=True)
    audits=[read(ROOT/'preflight'/key(c)/'result.json') for c in rows if c['source']!='missing']
    save('checks.json',audits)
    print('DONE',sum(r['ok'] for r in audits),len(audits),flush=True)
if __name__=='__main__':main()
