"""Replay a prior 12-task Monitor ablation without exporting the raw logs to disk."""
from pathlib import Path
import base64
import json
import shlex
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = '/mnt/data3/surf3/tb2-delta2-monitor12-20261213'
EXPECTED_SOURCE = 'c063151d04f7f77cf3540e77150a84f83165bec712f0cb02099ae9364bc23ccf'
SSH = ['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=12','-J','jumpServer','surf3-new']
def remote(script):
    return subprocess.check_output(SSH+['python3 -B -c '+shlex.quote(script)])


common = """from pathlib import Path
import json,hashlib,sys,gzip,base64
root=Path(%r)
def read(p):return json.loads(p.read_bytes())
""" % ROOT
source = common + """
import tarfile
with tarfile.open(root/'adaptive-src.tar.gz') as a:
 src={p.name.split('/')[-1]:a.extractfile(p).read() for p in a.getmembers() if p.name.startswith('hld-old/src/') and p.name.endswith('.mjs')}
 ids=[(n,hashlib.sha256(b).hexdigest()) for n,b in sorted(src.items())]
 assert hashlib.sha256(json.dumps(ids,separators=(',',':')).encode()).hexdigest()==%r
 print(json.dumps({n:base64.b64encode(b).decode() for n,b in src.items()}))
""" % EXPECTED_SOURCE
export = common + (HERE/'route-audit-source.py').read_text(encoding='utf8') + """
cases=[]
for j in read(root/'health.json')['rows']:
 if j['arm']!='monitor-off':continue
 a=next((root/'jobs'/j['job']).glob('*/agent/live'))
 assert read(a/'monitor-ablation.json')['monitorEnabled'] is False
 files=list((a/'kz').glob('*.jsonl'));assert len(files)==1
 try:data=files[0].read_bytes()
 except PermissionError:
  cases.append({'task':j['task'],'skip':'journal unavailable to experiment owner','events':[]})
  continue
 defs=RouteDefinitions();events=[]
 for line in data.splitlines():
  if not line.endswith(b'}'):continue
  e=json.loads(line)
  defs.inspect_event(e)
  kind=e['event']
  if kind=='delta_review_timing':
   e['routeDefinition']=defs.get(e['routeId'])
   events.append(e)
  elif kind in ('outcome','background_job_evidence','semantic_route_action','semantic_route_observation','semantic_route_selected','semantic_route_switched','semantic_planner_unavailable','delta_review_check_observed'):
   item={k:e[k] for k in ('event','to','route_id','callId','evidence_id','evidenceId','checks','active') if k in e}
   if e.get('evidence'):
    fields='id key complete executed nativeToolError jobStage tool shellStageCoverage pipelineNonzero category command exitCode stdout stderr reportedDiagnostic runtimeProbe rawHashes callId before after checkStatus executionStatus displayPartial arguments observedTargets dependenciesBefore dependenciesAfter shellStageReceipt timedOut aborted suspect noMatch'.split()
    item['evidence']={k:e['evidence'][k] for k in fields if k in e['evidence']}
   events.append(item)
 cases.append({'task':j['task'],'sha':hashlib.sha256(data).hexdigest(),'events':events})
assert len(cases)==12
sys.stdout.buffer.write(gzip.compress(json.dumps(cases).encode()))
"""
with tempfile.TemporaryDirectory() as tmp:
    folder=Path(tmp)
    for name,data in json.loads(remote(source)).items():
        assert Path(name).name==name and name.endswith('.mjs')
        (folder/name).write_bytes(base64.b64decode(data))
    node = ['node','--no-warnings','--loader',str(HERE.parents[1]/'HLD_cli/scripts/offline-dependency-loader.mjs'),
            str(HERE/'monitor-compat.mjs'),str(folder/'review-timing.mjs')]
    # node's --loader takes a URL on Windows.
    node[3]=(HERE.parents[1]/'HLD_cli/scripts/offline-dependency-loader.mjs').as_uri()
    subprocess.run(node,input=remote(export),check=True)
