"""Detached one-shot. No second start, no inference until smoke receipt matches."""
import os,sys,subprocess
assert __name__=='__main__' and __debug__ and len(sys.argv)==2
os.environ['PAIR_SOURCE']=sys.argv[1]
from prepare import H,L,N,free,read,digest,sha
assert N==sys.argv[1] and free() and not (H/'live').exists() and not (L/'launched').exists()
plan=read(L/'checked.json')
smoke=read(L/'smoke.json')
assert smoke['mode']=='smoke' and smoke['source']==N and smoke['signature']==digest(plan)
assert len(set(smoke['offline']))==5 and len(plan['jobs'])==25
assert {j['label'] for j in plan['jobs']}=={'delta_v4g'}
assert all(sha(k)==v for k,v in plan['files'].items())
os.umask(0o077)
log=H/('dispatch-'+N[:20]+'.log')
with log.open('xb') as f:
    p=subprocess.Popen([sys.executable,'-Bu',str(H/'queue_v4g.py'),'start',N],cwd=H,
                       stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print('Starting',p.pid,'log',log.name,'inspect report.py --brief after live/ appears')
