"""Fetch only native proposals and their recorded evidence from six finished trials."""
from pathlib import Path
import base64
import gzip
import hashlib
import json
import subprocess

output = Path(__file__).resolve().parent
remote = r'''
from pathlib import Path
import json,base64,gzip,hashlib
from datetime import datetime,timezone
root=Path('/mnt/sdb/home/lizh639/tb2-hld-v7-repair2-paired5-20261202')
tasks={'distribution-search','db-wal-recovery','fix-git'}
health=json.loads((root/'health.json').read_text())
trials=[]
for record in health['rows']:
    if record['task'] not in tasks:continue
    assert record['state'] in ('done','engineering_failure')
    trial=Path(record['result']['trial'])
    assert trial.is_relative_to(root/'jobs')
    live=trial/'agent/live'
    item={'task':record['task'],'arm':record['arm'],'reward':record['result']['reward'],
          'trial':str(trial),'source_sha256':{},'calls':[],'events':[]}
    for log in [live/'dsh.jsonl',*sorted((live/'kz').glob('*.jsonl'))]:
        raw=log.read_bytes()
        item['source_sha256'][str(log.relative_to(trial))]=hashlib.sha256(raw).hexdigest()
        for lineno,line in enumerate(raw.splitlines(),1):
            e=json.loads(line)
            if log.name=='dsh.jsonl':
                if e.get('type')=='tool_call':
                    item['calls'].append({'line':lineno,**{k:e[k] for k in ('callId','tool','input')}})
            elif e.get('event') in ('gate','outcome','tool_not_executed'):
                event={'source':str(log.relative_to(trial)),'line':lineno,**{k:e.get(k) for k in ('event','time','callId','commitSeq','eventIndex')}}
                if e['event']=='gate':
                    event.update(scope=e.get('scope'),reason=e.get('decision',{}).get('reason'))
                elif e['event']=='outcome':
                    event['evidence']=e['evidence']
                else:
                    event['error']=e.get('error')
                item['events'].append(event)
    trials.append(item)
assert len(trials)==6
data=json.dumps({'source_campaign':str(root),'sample':'both arms of distribution-search, db-wal-recovery, fix-git','trials':trials},separators=(',',':')).encode()
print(base64.b64encode(gzip.compress(data,mtime=0)).decode())
'''
ssh = ['ssh', '-T', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=12',
       '-i', 'C:/Users/54177/.ssh/cubestudio_notebook', 'lizh639@172.16.108.236', 'python3', '-']
response = subprocess.run(ssh, input=remote.encode(), capture_output=True, timeout=90, check=True)
archive = base64.b64decode(response.stdout, validate=False)
manifest = json.loads(gzip.decompress(archive))
assert len(manifest['trials']) == 6
(output/'paired-receipts.json.gz').write_bytes(archive)
print(json.dumps({'trials':len(manifest['trials']), 'bytes':len(archive),
                  'sha256':hashlib.sha256(archive).hexdigest()}))
