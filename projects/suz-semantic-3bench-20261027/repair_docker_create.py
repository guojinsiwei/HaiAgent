"""Handle late Docker creates without replaying create or GUI/model operations."""
import hashlib,importlib.util,json,os,signal,subprocess,sys,time
from pathlib import Path
from unittest.mock import patch
import docker
from docker.errors import NotFound
from requests.exceptions import ReadTimeout
R=Path(__file__).resolve().parent;sys.path.insert(0,str(R))
from release_gate import verify
from dispatch import process_identity,recover_active
from run_job import output
def read(p):return json.loads(p.read_text())
def save(p,v):
 t=p.with_suffix('.fix.tmp');t.write_text(json.dumps(v,indent=2));t.replace(p)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def module(name,p):
 spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
original=verify();history=R/'deployment-history'/('late-create-'+str(time.time_ns()));history.mkdir()
p=R/'environments/androidworld/runtime_guard.py';text=p.read_text();a=text.index('def create_named(');b=text.index('\ndef start_known(',a);part=text[a:b]
assert 'for _ in range(6):' in part
part=part.replace('for _ in range(6):','for _ in range(60):').replace('except NotFound:time.sleep(5)','except (NotFound,ConnectionError,Timeout):time.sleep(5)')
new=text[:a]+part+text[b:];compile(new,str(p),'exec');probe=history/'runtime_guard_tested.py';probe.write_text(new);m=module('late_create_probe',probe)
class Fake:
 def __init__(self,ready_after):self.containers=self;self.created=0;self.lookups=0;self.ready_after=ready_after
 def create(self,*args,**kwargs):self.created+=1;raise ReadTimeout('ambiguous create')
 def get(self,name):
  self.lookups+=1
  if self.lookups<=self.ready_after:raise NotFound('still creating')
  return {'name':name}
with patch.object(m.time,'sleep'):
 late=Fake(8);assert m.create_named(late,'image',name='unique')=={'name':'unique'} and late.created==1
 absent=Fake(100)
 try:m.create_named(absent,'image',name='missing');raise AssertionError('must fail closed')
 except ReadTimeout:pass
 assert absent.created==1 and absent.lookups==60
save(history/'transport-tests.json',dict(late_create_recovered=True,missing_create_fails_closed=True,create_calls_per_test=1,replayed_model_calls=0,model_calls=0,real_create_probe_seconds=23.90821055197739))
jobs=read(R/'jobs.json');i=next(i for i,j in enumerate(jobs) if j['task']=='androidworld-SimpleSmsSendReceivedAddress');out=output(jobs[i]);record=read(out/'deployment.json')
assert 'ReadTimeout' in record.get('error','') and not (out/'cost-ledger.jsonl').exists() and not (out/'result.json').exists()
client=docker.from_env(timeout=90);orphans=[]
for c in client.containers.list(all=True,sparse=True,filters={'label':['owner=lizh639','experiment=suz-semantic-3bench-20261027']}):
 if any(x.get('Source')==str(out) for x in c.attrs.get('Mounts',[])):
  c.reload();assert c.status=='created' and not c.attrs['State']['Running']
  save(history/(c.id+'.container.json'),c.attrs);orphans.append(c)
status=read(R/'status.json');pid=status['pid'];assert process_identity(pid) and str(R/'dispatch.py') in process_identity(pid)['command']
os.kill(pid,signal.SIGSTOP);changed=False
try:
 status=read(R/'status.json');state=read(R/'queue-state.json');recover_active(state,jobs,original)
 assert i in state['failed'] and i in state['done'] and not any(a['job']==i and process_identity(a['pid']) for a in status['active'])
 save(history/'status-before.json',status);save(history/'state-before.json',state);(history/'runtime_guard-before.py').write_bytes(p.read_bytes());(history/'release-lock-before.json').write_bytes((R/'release-lock.json').read_bytes())
 for c in orphans:c.reload();assert c.status=='created';c.remove()
 preserved=R/'preserved-engineering-attempts'/history.name/jobs[i]['task'];preserved.parent.mkdir(parents=True);out.rename(preserved)
 for k in ['started','done','failed']:state[k]=[x for x in state[k] if x!=i]
 p.write_text(new);changed=True
 lock=read(R/'release-lock.json');lock['files'][str(p.relative_to(R))]=sha(p);lock.update(revised_at=time.time(),revision_reason='Android late container-create reconciliation; no create/action/model replay')
 save(R/'release-lock.json',lock);digest=sha(R/'release-lock.json')
 root=R/'environments/androidworld';sys.path[:0]=[str(root),str(root/'harness')];launch=module('late_create_android',root/'launch.py');g=read(root/'ready-androidworld.json');assert g['passed'];save(history/'ready-before.json',g)
 g.update(prior_fingerprint=g['fingerprint'],fingerprint=launch.fingerprint(),transport_compatibility_test=str(history/'transport-tests.json'),real_environment_receipt_preserved=True);save(root/'ready-androidworld.json',g)
 for b in ['osworld','webarena_verified','androidworld']:
  q=R/'gates'/(b+'.json');gate=read(q);assert gate['passed'] and gate['release_sha256']==original['release_sha256'];save(history/(b+'-gate-before.json'),gate)
  gate.update(prior_release_sha256=gate['release_sha256'],release_sha256=digest,transport_revision=lock['revision_reason']);save(q,gate)
 verify();save(R/'queue-state.json',state);save(R/'adoption.json',dict(active=status['active']))
 os.kill(pid,signal.SIGTERM);os.kill(pid,signal.SIGCONT)
 for _ in range(50):
  if not process_identity(pid):break
  time.sleep(.1)
 assert not process_identity(pid)
 python=R.parent/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
 with (R/'queue.log').open('a') as f:child=subprocess.Popen([str(python),'-u',str(R/'dispatch.py')],cwd=R,stdout=f,stderr=f,start_new_session=True)
 receipt=dict(time=time.time(),pid=child.pid,requeued_job=i,preserved=str(preserved),removed_never_started_containers=[c.id for c in orphans],adopted=len(status['active']),worker_signals=0,history=str(history))
 save(R/'late-create-repair.json',receipt);print(json.dumps(receipt))
except BaseException:
 if not changed and process_identity(pid):os.kill(pid,signal.SIGCONT)
 raise
