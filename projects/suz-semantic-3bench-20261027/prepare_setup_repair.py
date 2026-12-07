"""Setup-only readiness fixes; real zero-model task checks precede clean retries."""
import hashlib,importlib.util,json,os,signal,subprocess,sys,time
from pathlib import Path
from unittest.mock import patch
R=Path(__file__).resolve().parent;sys.path.insert(0,str(R))
from release_gate import verify
from dispatch import process_identity
def read(p):return json.loads(p.read_text())
def save(p,v):
 t=p.with_suffix('.setup.tmp');t.write_text(json.dumps(v,indent=2));t.replace(p)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
original=verify();history=R/'deployment-history'/('setup-ready-'+str(time.time_ns()));history.mkdir()
changes={};osroot=R/'environments/osworld';ar=R/'environments/androidworld'
p=osroot/'desktop_ready.py';text=p.read_text();assert 'timeout=180' in text
text=text.replace('timeout=180','timeout=600').replace("                raise RuntimeError('Declared GUI application window not ready before inference')","                Path(output).write_text(json.dumps({'required_window_families':required,'mapped_windows':windows,'elapsed_seconds':time.monotonic()-started,'passed':False,'model_visible':False},indent=2))\n                raise RuntimeError('Declared GUI application window not ready before inference')")
changes[p]=text
helper='''"""Read-only initialization wait; no SMS re-send and no grading changes."""
import time
def received_messages_ready(reader,controller,timeout=180):
    deadline=time.monotonic()+timeout
    while True:
        rows=reader(controller)
        if rows:return rows
        if time.monotonic()>=deadline:
            raise TimeoutError('Initial SMS messages not available after readiness wait; no message replayed')
        time.sleep(1)
'''
changes[ar/'harness/setup_wait.py']=helper
p=ar/'harness/environments.py';text=p.read_text();old='        self.task=cls(params);self.task.initialize_task(self.env)';assert old in text
new='''        self.task=cls(params)
        if cls.__name__=='SimpleSmsReplyMostRecent':
            from setup_wait import received_messages_ready
            reader=self.task._get_received_messages
            self.task._get_received_messages=lambda controller: received_messages_ready(reader,controller)
            try:self.task.initialize_task(self.env)
            finally:del self.task._get_received_messages
        else:self.task.initialize_task(self.env)'''
changes[p]=text.replace(old,new)
p=ar/'harness/worker.py';text=p.read_text();text=text.replace('import argparse,json,os,sys,time,hashlib','import argparse,json,os,sys,time,hashlib,traceback')
text=text.replace("    except Exception as exc:status.update(stage='engineering_failure',error=type(exc).__name__+': '+str(exc)[:500])","    except Exception as exc:\n        traceback.print_exc()\n        status.update(stage='engineering_failure',error=type(exc).__name__+': '+str(exc)[:500])")
changes[p]=text
for p,text in changes.items():compile(text,str(p),'exec')
scope={};exec(helper,scope);counter=[]
def delayed(_):
 counter.append(1);return [] if len(counter)<3 else ['ready']
with patch.object(scope['time'],'sleep'):
 assert scope['received_messages_ready'](delayed,None)==['ready'] and len(counter)==3
 try:scope['received_messages_ready'](lambda _:[],None,timeout=0);raise AssertionError('must stop')
 except TimeoutError:pass
save(history/'offline-tests.json',dict(read_only_sms_wait=True,timeout_fails_closed=True,model_calls=0))
s=read(R/'status.json');pid=s['pid'];assert process_identity(pid) and str(R/'dispatch.py') in process_identity(pid)['command'];os.kill(pid,signal.SIGSTOP)
try:
 save(history/'status-before.json',read(R/'status.json'));(history/'release-lock-before.json').write_bytes((R/'release-lock.json').read_bytes());lock=read(R/'release-lock.json')
 for p,text in changes.items():
  dest=history/p.relative_to(R);dest.parent.mkdir(parents=True,exist_ok=True)
  if p.exists():dest.write_bytes(p.read_bytes())
  p.write_text(text);lock['files'][str(p.relative_to(R))]=sha(p)
 lock.update(revised_at=time.time(),revision_reason='Setup-only window readiness wait and asynchronous initial SMS read; unchanged actions, task parameters, grading')
 save(R/'release-lock.json',lock);digest=sha(R/'release-lock.json')
 for b in ['osworld','androidworld','webarena_verified']:
  p=R/'gates'/(b+'.json');g=read(p);save(history/(b+'-gate-before.json'),g)
  g.update(prior_release_sha256=g['release_sha256'],release_sha256=digest)
  if b!='webarena_verified':g.update(passed=False,reason='Awaiting actual zero-model setup and grading check for revised readiness')
  save(p,g)
 verify()
finally:
 if process_identity(pid):os.kill(pid,signal.SIGCONT)
python=R.parent/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
probes=[]
for b,i in [('osworld',47),('androidworld',145)]:
 with (R/('setup-repair-preflight-'+b+'.log')).open('w') as f:child=subprocess.Popen([str(python),'-u',str(R/'run_job.py'),'--job',str(i),'--preflight'],cwd=R,stdout=f,stderr=f,start_new_session=True)
 probes.append(dict(benchmark=b,job=i,pid=child.pid))
save(R/'setup-repair-start.json',dict(time=time.time(),history=str(history),probes=probes,model_calls=0));print(json.dumps(probes))
