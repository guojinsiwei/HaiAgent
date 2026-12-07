import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'JZ'))
from additive.config import make_config
spec=importlib.util.spec_from_file_location('protocol_migration',Path(__file__).with_name('migrate.py'))
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class MigrationEvidenceTests(unittest.TestCase):
    def test_only_protocol_derived_and_zero_start_are_archived(self):
        parent=Path(__file__).resolve().parent/'.test-tmp'
        parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=parent) as td:
            root=Path(td);stage=root/'maintenance/protocol-v3';train=root/'arms/baseline/train'
            (stage/'prepared').mkdir(parents=True);(train/'registry').mkdir(parents=True)
            cfg=make_config('baseline',design='solver_seed_v1')
            m.write(stage/'prepared/baseline.json',cfg);cfg['allow_live']=True
            body={'graph':cfg['graph'],'task_experiences':[],'collaboration_experiences':[],'training_task_ids':[]}
            initial_id='v-'+hashlib.sha256(json.dumps(body,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
            m.write(train/'registry/registry.json',{'audit_only':'original candidate registry'})
            m.write(train/'status.json',{'results':['original untouched snapshot']})
            for n in range(1,6):
                case=train/('task-%04d'%n);case.mkdir()
                version={'version_id':'derived' if n==3 else initial_id,**body}
                m.write(case/'execution.json',{'task':{'task_id':str(n)},'config':cfg,
                        'version':version,'source_sha256':'old-source'})
                if n==4:
                    m.write(case/'admission-wait.json',{'waiting':True,'model_requests':0,'agent_gui_actions':0})
                elif n==5:
                    (case/'model').mkdir();(case/'model/uncertain.pending').write_text('retain reservation')
                else:
                    (case/'episode').mkdir()
                    m.write(case/'episode/result.json',{'task_id':str(n),'status':'model_protocol_failure' if n==2 else 'agent_done','official_score':1.0})
                    m.write(case/'episode/trajectory.json',{'completed':True})
            retained_bytes=(train/'task-0001/episode/result.json').read_bytes()
            result=m.reconcile(root,'baseline',stage)
            self.assertEqual(result['invalidated_protocol'],['2'])
            self.assertEqual(result['invalidated_derived'],['3'])
            self.assertEqual(result['never_started'],['4'])
            self.assertEqual(set(result['train']['retained']),{'1','5'})
            self.assertEqual((train/'task-0001/episode/result.json').read_bytes(),retained_bytes)
            self.assertTrue((train/'task-0005/model/uncertain.pending').exists())
            self.assertEqual(m.read(train/'task-0005/provisioning-result.json')['status'],'engineering_failure')
            self.assertFalse((train/'registry').exists())
            self.assertTrue((stage/'invalidated/baseline/derived-state/train/registry/registry.json').exists())
            self.assertEqual(m.read(stage/'invalidated/baseline/protocol-failure/train/task-0002/episode/result.json')['official_score'],1.0)
            with self.assertRaises(FileExistsError):m.reconcile(root,'baseline',stage)


if __name__=='__main__':unittest.main()
