"""Offline restart regression tests; never launch workers, containers, or model calls."""
import collections
import hashlib
import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
if sys.platform=='win32':
    sys.modules.setdefault('fcntl',types.SimpleNamespace(LOCK_EX=2,LOCK_NB=4,flock=lambda *a:None))
spec=importlib.util.spec_from_file_location('dispatch_adoption_under_test',ROOT/'dispatch.py')
dispatch=importlib.util.module_from_spec(spec)
spec.loader.exec_module(dispatch)

class AdoptionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=ROOT/'runs')
        self.root=Path(self.tmp.name)
        self.root_patch=patch.object(dispatch,'R',self.root);self.root_patch.start()
        self.out_patch=patch.object(dispatch,'output',lambda job:self.root/'results'/job['task']);self.out_patch.start()
        lock=self.write(Path('release-lock.json'),{'files':{}})
        self.verified={'release_sha256':hashlib.sha256(lock.read_bytes()).hexdigest(),'passed':True,'model_calls':0}
        self.jobs=[{'benchmark':'osworld','task':str(i)} for i in range(150)]
        self.state=dict(started=[0],done=[],failed=[],held=[],preflight_failed=[],canary_passed=[],preflight_started=[])
    def tearDown(self):
        self.out_patch.stop();self.root_patch.stop();self.tmp.cleanup()
    def write(self,path,value):
        path=self.root/path;path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(value));return path
    def row(self,index=0,pid=123,probe=False):
        return dict(index=index,pid=pid,preflight=probe,script=str(self.root/'run_job.py'))
    def identity(self,index=0,probe=False,ticks=10):
        return dict(start_ticks=ticks,command=['python','-u',str(self.root/'run_job.py'),'--job',str(index)]+(['--preflight'] if probe else []))
    def result(self,index=0,converter=True,error=None):
        self.write(Path('results')/str(index)/'result.json',dict(official_score=0,error=error))
        self.write(Path('results')/str(index)/'controller.json',{'semanticTrace':{'current':{}}})
        self.write(Path('results')/str(index)/'agent.jsonl',dict(event='role_output',role='converter' if converter else 'solver'))
    def gate(self,benchmark='androidworld',release=None):
        if release is None:release=self.verified['release_sha256']
        self.write(Path('gates')/(benchmark+'.json'),dict(passed=True,benchmark=benchmark,release_sha256=release,model_calls=0))
    def test_adopt_live_worker_then_accept_zero_official_score(self):
        self.write(Path('adoption.json'),{'active':[self.row()]})
        with patch.object(dispatch,'process_identity',return_value=self.identity()):
            proc=dispatch.recover_active(self.state,self.jobs,self.verified)['0'][0]
            self.assertIsNone(proc.poll())
        self.result()
        with patch.object(dispatch,'process_identity',return_value=None):self.assertEqual(proc.poll(),0)
        self.assertEqual(self.state['started'],[0])
    def test_status_fallback_accepts_existing_job_field(self):
        row=self.row();row['job']=row.pop('index');row.pop('script')
        self.write(Path('status.json'),{'active':[row]})
        with patch.object(dispatch,'process_identity',return_value=self.identity()):
            self.assertEqual(list(dispatch.recover_active(self.state,self.jobs,self.verified)),['0'])
    def test_reject_wrong_job_script_flags_or_reused_pid(self):
        for identity in [self.identity(index=71),self.identity(probe=True),dict(start_ticks=10,command=['sh','-c',str(self.root/'run_job.py')+' --job 0'])]:
            with self.subTest(identity=identity),patch.object(dispatch,'process_identity',return_value=identity):
                with self.assertRaises(RuntimeError):dispatch.AdoptedProcess(self.row(),0,False,self.jobs[0],self.verified)
        row={**self.row(),'start_ticks':9}
        with patch.object(dispatch,'process_identity',return_value=self.identity()):
            with self.assertRaises(RuntimeError):dispatch.AdoptedProcess(row,0,False,self.jobs[0],self.verified)
    def test_missing_adoption_never_retries_unfinished_job(self):
        with self.assertRaisesRegex(RuntimeError,'explicit adoption'):dispatch.recover_active(self.state,self.jobs,self.verified)
    def test_finished_without_converter_or_with_grading_error_fails(self):
        for converter,error in [(False,None),(True,'official evaluator failed')]:
            with self.subTest(converter=converter,error=error):
                self.result(converter=converter,error=error)
                with patch.object(dispatch,'process_identity',return_value=None):
                    proc=dispatch.AdoptedProcess(self.row(),0,False,self.jobs[0],self.verified)
                    self.assertEqual(proc.poll(),1)
    def test_current_gate_clears_failure_but_old_release_does_not(self):
        self.state['preflight_failed']=['androidworld'];self.gate(release='old')
        dispatch.refresh_gates(self.state,self.verified);self.assertEqual(self.state['preflight_failed'],['androidworld'])
        self.gate();dispatch.refresh_gates(self.state,self.verified);self.assertEqual(self.state['preflight_failed'],[])
    def test_finished_preflight_uses_matching_gate(self):
        job={'benchmark':'androidworld','task':'example'};self.gate()
        with patch.object(dispatch,'process_identity',return_value=None):
            self.assertEqual(dispatch.AdoptedProcess(self.row(probe=True),0,True,job,self.verified).poll(),0)
    def test_pid_reuse_after_adoption_does_not_watch_unrelated_process(self):
        with patch.object(dispatch,'process_identity',return_value=self.identity()):
            proc=dispatch.AdoptedProcess(self.row(),0,False,self.jobs[0],self.verified)
        self.result()
        with patch.object(dispatch,'process_identity',return_value=dict(start_ticks=99,command=['unrelated'])):
            self.assertEqual(proc.poll(),0)
    def test_restart_finalizes_existing_workers_without_any_spawn(self):
        self.state['started']=[0,71];self.state['preflight_failed']=['androidworld']
        self.write(Path('jobs.json'),self.jobs);self.write(Path('queue-state.json'),self.state)
        self.write(Path('adoption.json'),{'active':[self.row(),self.row(index=71,pid=456)]})
        self.result(0);self.result(71,converter=False);self.gate()
        (self.root/'STOP').touch();(self.root/'logs').mkdir()
        with patch.object(dispatch,'verify',return_value=self.verified),patch.object(dispatch,'process_identity',return_value=None), \
             patch.object(dispatch,'old_counts',return_value={}),patch.object(dispatch,'available',return_value=(64,100)), \
             patch.object(dispatch,'acquire'),patch.object(dispatch,'release'),patch.object(dispatch.subprocess,'Popen') as spawn:
            dispatch.main()
        spawn.assert_not_called()
        state=json.loads((self.root/'queue-state.json').read_text())
        self.assertEqual(state['started'],[0,71]);self.assertEqual(state['done'],[0,71]);self.assertEqual(state['failed'],[71])
        self.assertEqual(state['preflight_failed'],[]);self.assertEqual(state['canary_passed'],['osworld'])
        self.assertFalse((self.root/'adoption.json').exists())
    def test_live_release_update_reverifies_and_dispatches_new_gate_without_restarting_worker(self):
        self.jobs[1]={'benchmark':'androidworld','task':'1'}
        self.state['preflight_failed']=['androidworld'];self.state['preflight_started']=['androidworld']
        self.write(Path('jobs.json'),self.jobs);self.write(Path('queue-state.json'),self.state)
        self.write(Path('adoption.json'),{'active':[self.row()]});self.result(0)
        (self.root/'logs').mkdir()
        live={'osworld':True,'androidworld':True};snapshots=[];verified_hashes=[]
        def verify_release():
            lock=(self.root/'release-lock.json').read_bytes();data=json.loads(lock)
            # The refreshed verifier must validate changed files, not merely accept a new hash.
            for name,digest in data['files'].items():
                self.assertEqual(hashlib.sha256((self.root/name).read_bytes()).hexdigest(),digest)
            digest=hashlib.sha256(lock).hexdigest();verified_hashes.append(digest)
            return dict(self.verified,release_sha256=digest)
        def identity(pid):
            if pid==123:return self.identity() if live['osworld'] else None
            if pid==456:return self.identity(index=1,ticks=20) if live['androidworld'] else None
            self.fail('Unexpected worker PID '+str(pid))
        worker=types.SimpleNamespace(pid=456,returncode=0,poll=lambda:None if live['androidworld'] else 0)
        def next_round(_seconds):
            snapshots.append(json.loads((self.root/'status.json').read_text()))
            if len(snapshots)==1:
                self.assertEqual(snapshots[-1]['preflight_failed'],['androidworld'])
                artifact=self.root/'infrastructure-revision.txt';artifact.write_text('repaired runner')
                lock=self.write(Path('release-lock.json'),{'files':{artifact.name:hashlib.sha256(artifact.read_bytes()).hexdigest()}})
                self.gate(release=hashlib.sha256(lock.read_bytes()).hexdigest())
            elif len(snapshots)==2:
                self.assertEqual(snapshots[-1]['preflight_failed'],[])
                self.assertEqual({a['job'] for a in snapshots[-1]['active']},{0,1})
                self.assertTrue(all(not a['preflight'] for a in snapshots[-1]['active']))
                live.update(osworld=False,androidworld=False);(self.root/'STOP').touch()
            else:self.fail('Dispatcher did not finish after the controlled workers exited')
        with patch.object(dispatch,'verify',side_effect=verify_release) as verifier, \
             patch.object(dispatch,'process_identity',side_effect=identity), \
             patch.object(dispatch,'old_counts',return_value=collections.Counter()), \
             patch.object(dispatch,'available',return_value=(64,100)),patch.object(dispatch,'acquire'), \
             patch.object(dispatch,'release'),patch.object(dispatch.time,'sleep',side_effect=next_round), \
             patch.object(dispatch.subprocess,'Popen',return_value=worker) as spawn:
            dispatch.main()
        self.assertEqual(verifier.call_count,2)
        self.assertNotEqual(verified_hashes[0],verified_hashes[1])
        spawn.assert_called_once()
        self.assertEqual(spawn.call_args.args[0][-2:],['--job','1'])
        self.assertNotIn('--preflight',spawn.call_args.args[0])
        state=json.loads((self.root/'queue-state.json').read_text())
        self.assertEqual(state['started'],[0,1]);self.assertEqual(state['done'],[0,1]);self.assertEqual(state['failed'],[])
        self.assertEqual(json.loads((self.root/'status.json').read_text())['release_sha256'],verified_hashes[1])

if __name__=='__main__':unittest.main()
