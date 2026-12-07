"""Read-only proof that the desktop probe discovers DH tools campaigns."""
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'projects/experiment-monitor'))
import monitor
c=monitor.load_config()
n=dict(c['nodes'][0],locations=[{'parent':'/var/tmp','prefixes':['longcli-dh-tools-']}],roots=[])
r=monitor.fetch_node(n,c['ssh_key'])
assert r['ok'],r.get('error')
rows=monitor.reconcile({'college':r})
print(json.dumps([{k:v for k,v in x.items() if k in
    ('method','root','status','graded_count','expected','active_count','failed_count')} for x in rows]))
assert any(x['method']=='dh_tools' and 'execution-repair3' in x['root'] for x in rows)
