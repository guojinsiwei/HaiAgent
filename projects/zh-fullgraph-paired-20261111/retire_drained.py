"""Retire only paused old dispatchers whose paid episode children have ended."""
from pathlib import Path
import os,json,signal,time
R=Path(__file__).resolve().parent
def identity(pid):
    p=Path('/proc',str(pid),'stat')
    if not p.exists():return None
    s=p.read_text().rsplit(')',1)[1].split();return {'state':s[0],'starttime':s[19]}
receipt=R/'RETIRED-v1-CONTROLLERS.json'
retired=json.loads(receipt.read_text()) if receipt.exists() else {}
for q in json.loads((R/'EXECUTOR-REPAIR-HANDOVER.json').read_text())['coordinators']:
    if q['key'] in retired:continue
    who=identity(q['pid']);assert who and who['starttime']==q['starttime'] and who['state']=='T'
    if any((identity(pid) or {}).get('state') not in (None,'Z','X') for pid in q['active_workers']):continue
    cmd=Path('/proc',str(q['pid']),'cmdline').read_bytes().split(b'\0')
    assert str(R/'batch.py').encode() in cmd and b'run' in cmd
    os.kill(q['pid'],signal.SIGTERM);os.kill(q['pid'],signal.SIGCONT)
    for _ in range(100):
        state=identity(q['pid'])
        if not state or state['state'] in ('Z','X'):break
        time.sleep(.1)
    else:raise RuntimeError('Old dispatcher did not retire')
    retired[q['key']]={'at':time.time(),**q,'paid_workers_signalled':0}
    receipt.write_text(json.dumps(retired,indent=2))
print(json.dumps({'retired':list(retired)}))
