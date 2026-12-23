"""A generator sees training aggregates only. Its diagnosis is never sent to the solver."""
from boot10 import setup,route
from engine import ROOT,read,save,digest,check
from build10 import R9,NATIVE,fp
from diagnostics10 import history9
from generate10 import generate,validate,fingerprint
from relay10 import Relay
from pathlib import Path
import os,hashlib,fcntl

def locked(path,data):
    if Path(path).exists():check(read(path)==data,'frozen '+str(path))
    else:save(path,data)
    return data

def hashfiles(paths):
    return digest({str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})

def generate_round(number,incumbent,history):
    config=read('design-lock.json')
    check(config['generator']==source() and config['diagnostics']==digest(read('diagnostics9.json')),'generator changed')
    path=ROOT/('generation-'+str(number)+'.json')
    records=read('diagnostics9.json')
    intent=dict(index=number,parent=incumbent,feedback=digest(history),study=digest(config))
    locked(path.with_suffix('.intent.json'),intent)
    if path.exists():
        frozen=read(path);check(frozen['intent']==intent,'drift');candidates=frozen['candidates']
    else:
        route()
        call=Relay(ROOT/'generation',digest(config),max_calls=12)
        candidates=generate(incumbent,records,history,number,2,call)
        locked(path,dict(intent=intent,candidates=candidates))
    check(len(candidates)==2 and len({fingerprint(validate(x)) for x in candidates})==2,'duplicate')
    return candidates

def source():
    return hashfiles([ROOT/n for n in ('design10.py','diagnostics10.py','generate10.py','relay10.py','boot10.py','workflow10.mjs')])

def initial():
    check(ROOT==Path.cwd() and fp(ROOT/'native')==NATIVE and not Path('campaign.json').exists(),'stage')
    check(read(R9/'progress.json')['status']=='no_intervention' and
          digest(read(R9/'campaign.json'))=='72da5044aed35b8d02c2929f891915a91c13c8669067d1d4cbaf5934ebae57de','R9 drift')
    records=locked('diagnostics9.json',history9(R9))
    check(sum(x['trials'] for x in records)==36,'missing triples')
    locked('design-lock.json',dict(name=ROOT.name,native=NATIVE,diagnostics=digest(records),generator=source(),
        generations=2,candidates=2,train_per_generation=6,validation=8,metric='official_binary_only'))
    for c in generate_round(1,None,[]):print(fingerprint(c),c['rules'],flush=True)

if __name__=='__main__':
    os.umask(0o077)
    with open('controller10.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        setup()
        initial()
