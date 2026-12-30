"""Restore and grade one no-model copy of every checkpoint, before any billable work."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import dispatch as ds, os, tempfile, bank_tb,host
from infra_tb import save,read,now,serial,sha
from settings200 import CFG, ARMS, TEMPS, CAP, AUX
from fork_gate import require
import fork_gate,limit200
B=ds.B
def inspect():
    os.umask(0o077)
    require(not fork_gate.held() and not (B/'launched.json').exists(), 'active or stopped')
    points=ds.points_mix.build()
    pairs=bank_tb.retrieve(points)
    save(B/'targets.json',points)
    print([(x['task'],x['cut'],len(x['records']),pairs[x['task']][0]['task']) for x in points],flush=True)
    trace={n.name:sha(n.read_bytes())for n in B.iterdir()if n.suffix in ('.mjs','.yml','.py') and n.name!='status.py'}
    header=dict(id=sha(serial(trace)),cfg=CFG,cap=None,batch_ceiling_cny=None,arms=list(ARMS),turns=CAP,
             temperature=TEMPS,auxiliary_temperature=AUX,maxRequests=400,maxTools=600,seconds=7200)
    limit200.install()
    fork_gate.initialize(header)
    group=Path(tempfile.mkdtemp(prefix='restore-',dir=B))
    jobs=[(p,j)for p,j in ds.jobs(header,points,True) if j['arm']=='high']
    with ThreadPoolExecutor(3) as pool:
        results=[f.result()for f in [pool.submit(ds.execute,group,p,j,{}) for p,j in jobs]]
    require(len(results)==5 and all(z['offline'] and z['score']==0 for z in results),'restored nonzero')
    require(not list(group.glob('*/physical.jsonl')),'unexpected physical')
    save(B/'restoration.json',dict(at=now(),group=group.name,targets=sha(serial(points)),files=trace,zero=5))
    print('RESTORED: 5 official zeros; no model calls')
if __name__=='__main__':inspect()
