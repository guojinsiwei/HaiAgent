"""Single authorized fresh trial for Recuris 61810_traps."""
import subprocess,sys,os
os.environ['PAIR_SOURCE']='7f6523d7b879ebedf5f1748e7b7a5fd9d7585cde21a82e1e0b32976fb65940a1'
from prepare import H,L,read,digest,sha,R,free
assert __name__=='__main__' and __debug__ and len(sys.argv)==1
assert free() and not (H/'live').exists() and not list((L/'runs').iterdir()) and not (L/'launched').exists()
plan=read(L/'checked.json')
proof=read(L/'smoke.json')
assert proof['signature']==digest(plan) and proof['source']==R and proof['mode']=='smoke'
assert all(sha(p)==h for p,h in plan['files'].items())
c,=plan['jobs']
assert c['label']=='recuris' and c['row']['id']=='longcli:61810_traps'
os.umask(0o077)
with (H/'launch.log').open('xb') as log:
 p=subprocess.Popen([sys.executable,'-Bu',str(H/'retry.py'),'start'],cwd=H,
   stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
print(p.pid,c['job'])
