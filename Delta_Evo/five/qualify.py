"""Check both actual DSH bindings offline. No model requests."""
import sys,os,time,json,traceback,subprocess,tempfile
from pathlib import Path
from five import *
from concurrent.futures import as_completed
class OfflineComplete(Exception):pass

def offline(c):
    row=c['row']
    folder=Path(tempfile.mkdtemp(prefix=c['job']+'-',dir=ROOT/'probes'))
    a=folder/'audit'
    a.mkdir()
    j=engine.make(row,'parent',digest([c['experiment'],'offline']),c['policy'])
    save(folder/'job.json',j)
    def run(spec):
        check(spec['image']==row['image_id'] and spec['workspace']==row['workdir'],'image')
        # The admission gate returns 503 locally before it can open any model connection.
        def local(job,policy,out,offline):return gate.gate(job,policy,out,True)
        try:
            engine.invoke(j,spec,a,test_gate=local)
        except (RuntimeError,subprocess.CalledProcessError):
            pass
        pin=read(a/'pair-identity.json')
        check(pin['source']==j['source'] and pin['policy']==j['policy'] and pin['workerId']==B['worker']
              and pin['route']['model']==MODEL and pin['experiment']==j['experiment'],'offline worker mismatch')
        records=engine.lines(a/'host-ledger.jsonl')
        check(bool(records) and all(v['event']=='reserved' and v['model']==MODEL for v in records),'offline gate')
        raise OfflineComplete
    try:
        evaluate(j,a,folder/'scratch',run)
    except OfflineComplete:
        print('DSH VERIFIED',row['id'],c['label'],folder.name,flush=True)
        return folder.name
    except Exception:
        print('FAILED',row['id'],c['label'],folder,flush=True)
        raise
    raise RuntimeError('missing dry run')

def qualify(b):
    items,adapter=prepare(b)
    check(len({x['id'] for x in items})==len(items)==6 and all(r['benchmark']==b and r['workdir']==DOM[b]
          and r['id']==b+':'+r['task'] and r['split']=='validation' and host.image_id(r['image_id'])==r['image_id'] for r in items),'scope')
    rows.update({x['id']:x for x in items})
    cfg=dict(binding=B,adapter=adapter,plan=dict(validation=items),model=MODEL,effort='low',
             peer=gate.PEER,endpoint=gate.ENDPOINT,wall=3000 if b=='swepro' else 7200,
             max_requests=400,max_tools=600,limit_cny=50,workers=8,api_slots=4)
    cases=ex.cases(cfg,'validation',ARMS)
    check(len(cases)==len({x['experiment'] for x in cases})==12,'jobs')
    # Each environment type with each source, and a real Docker check for each unique image.
    probes=cases[:2]
    seen={probes[0]['row']['image_id']}
    for c in cases[2:]:
        image=c['row']['image_id']
        if image in seen:continue
        probes.append(c)
        seen.add(image)
    with ThreadPoolExecutor(3) as pool:
        checks=list(pool.map(offline,probes))
    check(not ex.blocked(),'hold')
    out=ROOT/'plans'/(b+'.json')
    check(not out.exists(),'exists')
    save(out,dict(cfg=cfg,jobs=cases,checks=checks,at=time.time(),pin=digest([cfg,cases])))
    print('VERIFIED',b,len(checks),[x['task'] for x in items],flush=True)

if __name__=='__main__':
    init()
    for b in sys.argv[1:]:
        qualify(b)
