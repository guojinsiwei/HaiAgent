"""Obtain actual first-turn public inputs with the frozen offline DSH gate."""
import os,sys,time,json,hashlib,concurrent.futures as cf,traceback,uuid,fcntl
from pathlib import Path
os.umask(0o077)
B=Path.cwd()
assert B.name in ('eager-tba-20261227','eager-swe0-20261227','eager-swe1-20261227')
sys.path.insert(0,str(B))
import fork_gate as gate
from fork_gate import require,save,read,now,serial,sha,redact
if 'tba' in B.name:import tba_backend as backend
else:import swe_backend as backend
def main():
    fd=(B/'capture.lock').open('a')
    fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
    require(not gate.held() and not (B/'started.json').exists(),'scope or hold')
    plan,pts=backend.prepare()
    def one(pt):
        d=B/'offline'/pt['id']
        dst=d/'input.json'
        try:
            if dst.is_file():
                m=read(dst)
            else:
                m=backend.capture(plan,pt,d/('zero-'+uuid.uuid4().hex[:7]))
            require(sha(serial(m))==gate._inputs[pt['id']+'/high'],'first prompt mismatch')
            save(dst,m)
            print('OK',pt['task'],len(serial(m)),len(m['messages']),flush=True)
            return sha(serial(m))
        except Exception as e:
            print('REVIEW',pt['task'],redact(str(e)),[(Path(f.filename).name,f.lineno) for f in traceback.extract_tb(e.__traceback__)],flush=True)
    with cf.ThreadPoolExecutor(6 if 'tba' in B.name else 4) as pool:
        results=list(pool.map(one,pts))
    require(all(results),'off-line capture incomplete')
    save(B/'captured.json',dict(at=now(),plan=plan['id'],inputs={p['id']:sig for p,sig in zip(pts,results)}))
if __name__=='__main__':main()
