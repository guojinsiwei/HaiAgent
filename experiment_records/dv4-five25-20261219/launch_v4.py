"""Launch only after a matching 5/5 smoke pass. No duplicate start."""
import os,subprocess,sys
from v4_bundle import H,L,N,free,read,digest
assert __name__=='__main__' and sys.argv[1:]==[N] and free() and not (H/'five').exists()
plan=read(L/'checked.json')
smoke=read(L/'smoke.json')
assert smoke['mode']=='smoke' and smoke['source']==N and smoke['signature']==digest(plan)
assert len(smoke['offline'])==5 and len(plan['jobs'])==25
os.umask(0o077)
log=H/('dispatch-'+N[:20]+'.log')
with log.open('xb') as f:
    p=subprocess.Popen([sys.executable,'-Bu',str(H/'run.py'),'start',N],cwd=H,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print('Starting',p.pid,'log',log.name,'check report.py --brief after five/ appears')
