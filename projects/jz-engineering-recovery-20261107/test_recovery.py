import ast
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import engineering_recovery as recovery
import lease_queue
import migrate_engineering
from build_service_v6 import JOBS

BASE=Path(__file__).parent/'.test-tmp';BASE.mkdir(exist_ok=True)

class Tests(unittest.TestCase):
    def test_async_start_is_idempotent(self):
        with tempfile.TemporaryDirectory(dir=BASE) as tmp:
            namespace={'ROOT':Path(tmp),'time':__import__('time'),'save':recovery.write,'read':recovery.read}
            # No executor runs backend work in this test: inspect enqueue count.
            exec('class Service:\n'+JOBS,namespace)
            service=namespace['Service']();service.lock=threading.Lock()
            class Queue:
                count=0
                def submit(self,*args):self.count+=1
            service.queue=Queue();body={'job_id':'a'*32,'sites':['shopping']}
            self.assertEqual(service.lease_start(body),service.lease_start(body))
            self.assertEqual(service.queue.count,1)
            with self.assertRaises(ValueError):service.lease_start(dict(body,sites=['reddit']))

    def test_lease_poll_does_not_resubmit_initialization(self):
        calls=[]
        def rpc(broker,path,body):
            calls.append(path)
            if path=='/lease/start':return {'job_id':body['job_id']}
            if calls.count('/lease/poll')==1:return {'status':'queued'}
            return {'status':'ready','result':{'lease':'private','urls':{}}}
        result=lease_queue.acquire({},['shopping'],rpc,sleep=lambda _:None)
        self.assertEqual(result['lease'],'private');self.assertEqual(calls.count('/lease/start'),1)

    def test_bad_backend_is_reported_without_model_outcome(self):
        def rpc(broker,path,body):
            return {'job_id':body['job_id']} if path.endswith('start') else {'status':'failed','error':'readiness failed'}
        with self.assertRaisesRegex(RuntimeError,'readiness failed'):
            lease_queue.acquire({},['shopping'],rpc)

    def run_fixture(self,first_requests):
        with tempfile.TemporaryDirectory(dir=BASE) as tmp:
            case=Path(tmp)/'arms/full/train/task-0001';case.mkdir(parents=True)
            calls=[];stopped=[False]
            def raw(cfg,cl,env,task,path,purpose,version,stop):
                calls.append(path);(path/'episode').mkdir(parents=True)
                status='engineering_failure' if len(calls)==1 else 'agent_done'
                result={'status':status,'actual_requests':first_requests if len(calls)==1 else 1,'actions':0,'official_score':None if len(calls)==1 else 1}
                recovery.write(path/'episode/result.json',result);return result
            def sleep(seconds):
                if first_requests:stopped[0]=True
            with patch.object(recovery.time,'sleep',sleep):
                result=recovery.run_owned(raw,{'arm':'full'},None,None,{'task_id':'t','split':'train'},case,'episode',{'version_id':'v'},lambda:stopped[0])
            if first_requests:
                self.assertEqual(len(calls),1);self.assertEqual(result['status'],'paused')
                self.assertTrue((case/'engineering-pending.json').exists())
            else:
                self.assertEqual(len(calls),2);self.assertEqual(result['official_score'],1)
                self.assertTrue((case/'episode/result.json').is_file())
                self.assertTrue((case/'engineering-attempts/attempt-001/episode/result.json').exists())

    def test_zero_start_one_bounded_retry(self):self.run_fixture(0)
    def test_paid_error_parks_instead_of_replaying_or_skipping(self):self.run_fixture(1)

    def test_reconciliation_only_archives_engineering_failures(self):
        with tempfile.TemporaryDirectory(dir=BASE) as tmp:
            root=Path(tmp).resolve();stage=root/'maintenance/repair';stage.mkdir(parents=True)
            for i,status in enumerate(['agent_done','engineering_failure','model_protocol_failure'],1):
                case=root/'arms/full/train'/('task-%04d'%i);(case/'episode').mkdir(parents=True)
                recovery.write(case/'execution.json',{'task':{'task_id':str(i)},'version':{'version_id':'g0'}})
                recovery.write(case/'episode/result.json',{'status':status,'official_score':None if status=='engineering_failure' else 0,'actual_requests':3})
                recovery.write(case/'episode/trajectory.json',{'task_id':str(i)})
            manifest=migrate_engineering.reconcile(root,'full',stage)
            self.assertEqual(set(manifest['train']['retained']),{'1','3'})
            self.assertEqual(len(manifest['engineering_rerun']),1)
            self.assertFalse((root/'arms/full/train/task-0002').exists())
            self.assertEqual(recovery.read(Path(manifest['engineering_rerun'][0]['archive'])/'episode/result.json')['actual_requests'],3)

    def test_prepare_zh_launcher_keeps_agent_source_and_adds_replay(self):
        with tempfile.TemporaryDirectory(dir=BASE) as tmp:
            root=Path(tmp).resolve();stage=root/'maintenance/repair';stage.mkdir(parents=True)
            template=Path(__file__).parents[1]/'zh-seventh-20261107/deploy/launch_zh.py'
            entry=root/'launch_zh.py';entry.write_text(template.read_text())
            recovery.write(root/'launch.json',{'active_entry':str(entry),'workers':{'full':999}})
            new=migrate_engineering.prepare(root,['full'],stage,root/'launch.json')
            code=new.read_text();compile(code,str(new),'exec')
            self.assertIn('engineering_recovery.run_owned',code)
            self.assertIn('engineering-reconciliation.json',code)
            self.assertIn("verify_prepared(root/'prepared')",code)
            self.assertIn('engineering-zero-start.json',entry.read_text())

    def test_model_clock_and_session_deferred_until_actual_model_request(self):
        called=[]
        class Client:
            actual_requests=1;cost=.01
            def complete(self,*a):return {'value':1}
            def close(self):called.append('close')
        def factory():called.append('opened');return Client()
        value=recovery.DeferredClient(factory,{'model':'glm-5.3-flash','reasoning_effort':'low'},BASE)
        self.assertEqual(value.actual_requests,0);self.assertEqual(value.cost,0)
        self.assertEqual(called,[])
        self.assertEqual(value.complete('solver',[])['value'],1)
        self.assertEqual(called,['opened']);self.assertEqual(value.cost,.01)
        value.close();self.assertEqual(called,['opened','close'])

    def test_function_key_names(self):
        from browser_compat import key_name
        self.assertEqual(key_name('Control+f5'),'Control+F5')
        self.assertEqual(key_name('f12'),'F12')
        self.assertEqual(key_name('f'),'f')

    def test_grader_repairs_invalid_output_preserving_original_criteria(self):
        from grader_compat import grade
        class Client:
            calls=[]
            def complete(self,role,messages):
                self.calls.append(messages)
                return 'N/A' if len(self.calls)==1 else 'incorrect'
        client=Client();messages=[{'role':'user','content':'question q; reference answer r; student answer p; partially correct'}]
        self.assertEqual(grade(client,messages),'incorrect')
        self.assertEqual(client.calls[1][0],messages[0]);self.assertEqual(len(client.calls),2)

    def test_grader_unknown_transport_failure_is_not_replayed(self):
        from grader_compat import grade
        class Client:
            count=0
            def complete(self,*args):self.count+=1;raise RuntimeError('uncertain transport')
        client=Client()
        with self.assertRaises(RuntimeError):grade(client,[{'role':'user','content':'partially correct'}])
        self.assertEqual(client.count,1)

if __name__=='__main__':unittest.main()
