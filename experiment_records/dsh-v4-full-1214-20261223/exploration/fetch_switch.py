from slices import *
import subprocess
p,_,_=read()
paths={g['delta_v4']['blind']:g['delta_v4']['path']for (b,t,n),g in p.items() if b=='new'}
src='paths='+repr(paths)+'\n'+Path('switch_events.py').read_text()
reply=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=12','-o','StrictHostKeyChecking=yes','surf3-new','cd /mnt/data3/surf3/motivation-classics-20261220/dsh-v4-full-1214-20261223 && python3 -B -'],input=src.encode(),capture_output=True)
if reply.returncode:raise RuntimeError(reply.stderr.decode()[-500:])
Path('switches.jsonl').write_bytes(reply.stdout)
print(len(reply.stdout.splitlines()))
