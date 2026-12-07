import importlib.util,os,sys,tempfile,unittest,subprocess,time
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import json
spec=importlib.util.spec_from_file_location('supervisor',Path(__file__).with_name('no_tools_supervisor_v3.py'))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class ProcessTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
  self.p=self.root/'123';self.p.mkdir()
 def fixture(self,state='S',cmd=None,start='100'):
  if cmd is None:cmd=str(Path('/expected/campaign')).encode()
  (self.p/'stat').write_text('123 (name with spaces) '+' '.join([state]+['0']*18+[start]))
  (self.p/'cmdline').write_bytes(cmd)
 def check(self,**kw):return m.process_status(123,root=Path('/expected/campaign'),proc_root=self.root,uid=self.p.stat().st_uid,**kw)
 def test_zombie_empty_cmdline_is_finished(self):
  self.fixture('Z',b'');self.assertEqual(self.check()['status'],'exited')
 def test_running_owned_process(self):
  self.fixture();self.assertEqual(self.check(expected_start='100')['status'],'running')
 def test_reused_pid_never_owned(self):
  self.fixture(start='200');self.assertEqual(self.check(expected_start='100')['status'],'reused')
 def test_foreign_process_is_not_exception(self):
  self.fixture(cmd=b'/unrelated');self.assertEqual(self.check()['status'],'foreign')
 def test_live_empty_is_uncertain_not_dead(self):
  self.fixture(cmd=b'');self.assertEqual(self.check()['status'],'unknown')
 def test_disappeared_process(self):self.assertEqual(self.check()['status'],'exited')
 def test_unreadable_is_uncertain(self):
  self.fixture()
  with patch.object(Path,'read_text',side_effect=PermissionError):self.assertEqual(self.check()['status'],'unknown')
 def test_malformed_stat_no_crash(self):
  (self.p/'stat').write_text('bad');self.assertEqual(self.check()['status'],'unknown')
 def test_empty_exception_message_still_identifiable(self):
  self.assertEqual(m.error_record(AssertionError())['reason'],'AssertionError')
 @unittest.skipIf(os.name=='nt','requires POSIX process lifecycle')
 def test_actual_zombie_with_empty_cmdline(self):
  p=subprocess.Popen([sys.executable,'-c','pass'])
  try:
   for _ in range(100):
    status=m.process_status(p.pid,root=Path('/never-owned'))
    if status['status']=='exited':break
    time.sleep(.01)
   self.assertEqual(status['status'],'exited')
  finally:p.wait(timeout=5)
class SchedulerTests(unittest.TestCase):
 def exercise(self,inject_unknown=False):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);(root/'jobs').mkdir();phase=[0];started=[];pids={};signals=[]
   def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value))
   def trial(row,key):
    job=m.METHOD+'--'+row['task'];started.append(job)
    save(root/'jobs'/job/'health.json',{'pid':pids[job],'started':time.time(),'updated':time.time()})
   class Process:
    def __init__(self,target,args):self.target=target;self.args=args;self.pid=100+len(started)
    def start(self):
     job=m.METHOD+'--'+self.args[0]['task'];pids[job]=self.pid;self.target(*self.args)
    def join(self,*a):pass
   def status(pid,**kw):
    if pid==999:return {'status':'running','start':'999'}
    if inject_unknown and phase[0]==1 and pid==100:return {'status':'unknown'}
    job=next((j for j,p in pids.items() if p==pid),None)
    if job and (root/'jobs'/job/'summary.json').exists():return {'status':'exited','start':str(pid)}
    return {'status':'running','start':str(pid)}
   def sleep(seconds):
    phase[0]+=1
    if phase[0]>8:raise RuntimeError('test scheduler did not terminate')
    if not inject_unknown or phase[0]>=2:
     for job in started:save(root/'jobs'/job/'summary.json',{'state':'awaiting_grade','stop_reason':'model_submit'})
   save(root/'grading-launch.json',{'pid':999});save(root/'grading-health.json',{'errors':{}})
   common=SimpleNamespace(save=save,validate=lambda:{'tasks':[{'task':str(i)} for i in range(7)],'wall_seconds':7200})
   runner=SimpleNamespace(trial=trial,preserve_task=lambda *a:self.fail('unexpected task cleanup'))
   with patch.object(m,'ROOT',root),patch.dict(sys.modules,{'common':common,'runner':runner}),\
       patch.object(m,'process_status',status),patch.object(m.multiprocessing,'get_context',return_value=SimpleNamespace(Process=Process)),\
       patch.object(m.time,'sleep',sleep),patch.object(m.os,'kill',side_effect=lambda *a:signals.append(a)):
    m.main('offline-fixture')
   return started,signals,json.loads((root/'health.json').read_text())
 def test_completed_children_allow_next_task(self):
  started,signals,h=self.exercise();self.assertEqual(len(started),7);self.assertEqual(signals,[])
  self.assertEqual(h['state'],'generation_complete');self.assertEqual(len(h['completed']),7)
 def test_observation_error_does_not_kill_siblings(self):
  started,signals,h=self.exercise(True);self.assertEqual(len(started),6);self.assertEqual(signals,[])
  self.assertEqual(h['state'],'needs_attention');self.assertEqual(len(h['completed']),6)
  self.assertEqual(len(h['pending']),1);self.assertEqual(h['fatal'],'process_observation_uncertain')
if __name__=='__main__':unittest.main()
