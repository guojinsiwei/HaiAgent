"""Pause only verified campaign dispatchers; paid workers drain unchanged."""
import json
from pathlib import Path
from server_command import run

CODE = r'''
import json,pathlib,os,signal,time
reports=[]
for arm in ('v5','v6'):
 r=pathlib.Path('/data/share/lizh639/sage-'+arm+'-repair72-20261126')
 s=json.loads((r/'supervisor-status.json').read_text())
 pid=s['child_pid'];p=pathlib.Path('/proc')/str(pid)
 if not p.exists():raise RuntimeError('Coordinator already exited: inspect receipt before continuation')
 stat=(p/'stat').read_text().split();argv=(p/'cmdline').read_bytes().split(b'\0')
 assert stat[21]==str(s['child_start']) and str(r/'resume_campaign.py').encode() in argv
 assert b'--one' not in argv and b'--propose' not in argv
 os.kill(pid,signal.SIGSTOP)
 receipt=dict(coordinator_pid=pid,start=stat[21],argv=[a.decode() for a in argv if a],at=time.time(),
  reason='User requested remaining protocol repair and paired revalidation; paid workers drain unchanged')
 (r/'PROTOCOL-REPAIR-DRAIN.json').write_text(json.dumps(receipt,indent=2))
 reports.append(dict(root=str(r),receipt=receipt,status=json.loads((r/'status.json').read_text())))
print(json.dumps(reports))
'''

if __name__=='__main__':
 result=run(CODE,timeout=60)
 out=Path(__file__).resolve().parents[1]/'runs/retrain72-20261126/repair3'
 out.mkdir(exist_ok=True)
 (out/'PAUSED.json').write_text(result,encoding='utf-8')
 print(result)
