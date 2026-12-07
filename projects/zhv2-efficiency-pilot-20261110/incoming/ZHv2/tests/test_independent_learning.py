"""Independent learning uses disposable original-source fixtures, no API or GUI."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_batch_input_evidence as fixtures
from python.batch_learning import learn_batch_lanes, _validate_lane_proposal
from python.collaboration_learning import _bytes, _command

ROOT=Path(__file__).resolve().parents[1]/'.test-tmp'
ROOT.mkdir(exist_ok=True)


def setup(root, arm='full'):
    registry=root/'registry'
    _command('node','init',str(registry),'--main-workflow','yes')
    current=_command('node','runtime-config',str(registry),'--mode','enforce')
    manifest,sources=fixtures.BatchInputEvidenceTests().batch()
    files=[]
    for i,source in enumerate(sources):
        source['snapshot']['collaborationEvolution']=copy.deepcopy(current['config'])
        path=root/f'train-{i}.json';path.write_bytes(_bytes(source['snapshot']));files.append(path)
    cfg={'batch_registry':str(registry),'online_ablation_arm':arm,'role_model':'offline',
         'max_output_tokens':1000,'task_id':'offline-review',
         'shared_budget':{'path':'original-ledger','total_limit_cny':1000,'bucket_limit_cny':1000,'bucket':'ablation'}}
    return cfg,manifest,files,current


class Client:
    testing=True
    def __init__(self,lane,broken=False,wrong_kind=False):
        self.lane=lane;self.broken=broken;self.wrong_kind=wrong_kind
        self.inputs=[];self.systems=[];self.purposes=[];self.calls={};self.spent=0;self.shared=None
    def complete(self,purpose,payload):
        data=json.loads(payload['messages'][1]['content'])
        self.inputs.append(data);self.systems.append(payload['messages'][0]['content']);self.purposes.append(purpose)
        self.calls[len(self.calls)+1]={'id':len(self.calls)+1,'status':'settled','charge_cny':0}
        if self.broken:return 'not json'
        source={'task_id':data['task']['taskId'],'snapshot_sha256':data['source_sha256'],
                'evidence_ids':[],'event_indices':[0,1],'outcome':'unknown'}
        result={'experiences':[],'retire_ids':[],'reason':'Offline independent learning fixture'}
        if self.lane=='task':
            result['experiences']=[{'kind':'collaboration' if self.wrong_kind else 'task',
                'condition':'A form repeats a rejected value','avoid_when':'The field is already correct',
                'lesson':'Check the current field value before choosing a repair',
                'roles':{'planner':'Review the current goal','solver':'Use the current field state',
                         'monitor':'Compare the observed value with the goal'},
                'signals':['rejected form value'],'sources':[source]}]
        else:
            result.update(workflow_decision={'action':'change','reason':'Offline source-grounded graph fixture'},
                workflow_patch={'base_sha256':data['workflow_review_contract']['base_sha256'],
                    'upsert_nodes':[],'remove_node_ids':[],'max_model_requests':40},workflow_sources=[source])
        return json.dumps(result)


class IndependentLearningTests(unittest.TestCase):
    def test_both_invocations_have_independent_clients_outputs_and_the_same_parent(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            root=Path(tmp);cfg,manifest,files,current=setup(root);clients={};configs={}
            def factory(lane,config,directory):
                configs[lane]=copy.deepcopy(config)
                clients[lane]=Client(lane);return clients[lane]
            result=learn_batch_lanes(cfg,manifest,files,root/'learning',factory)
            self.assertEqual(set(result['lanes']),{'task','workflow'})
            self.assertEqual([r['lane'] for r in result['candidates']],['task','workflow'])
            for lane in clients:
                self.assertEqual(result['lanes'][lane]['status'],'candidate_recorded')
                self.assertEqual(len(clients[lane].inputs),1)
                self.assertEqual(clients[lane].inputs[0]['existing_workflow'],current['config']['workflow'])
                self.assertEqual(result['lanes'][lane]['candidate']['parent'],current['registry_version_id'])
                self.assertEqual(configs[lane]['max_requests'],2)
                self.assertEqual(configs[lane]['budget_cny'],2)
                self.assertEqual(configs[lane]['shared_budget'],cfg['shared_budget'])
                self.assertEqual(clients[lane].inputs[0]['learning_lane']['other_lane_output_supplied'],False)
            self.assertNotIn('workflow_review_contract',clients['task'].inputs[0])
            self.assertTrue(clients['workflow'].inputs[0]['workflow_review_contract']['require_decision'])
            self.assertNotIn('Graph schema:',clients['task'].systems[0])
            self.assertNotIn('Policy schema:',clients['task'].systems[0])
            self.assertNotIn('Propose at most ONE replacement workflow',clients['task'].systems[0])
            self.assertNotIn('Synthesize conditional task lessons and collaboration lessons',clients['task'].systems[0])
            self.assertNotIn('Synthesize collaboration lessons',clients['task'].systems[0])
            self.assertNotIn('no_change workflow decision',clients['task'].systems[0])
            self.assertNotIn('Synthesize conditional task lessons',clients['workflow'].systems[0])
            self.assertEqual(clients['task'].purposes,['collaboration_learning_task_batch'])
            self.assertEqual(clients['workflow'].purposes,['collaboration_learning_workflow_batch'])
            after=_command('node','runtime-config',cfg['batch_registry'],'--mode','enforce')
            self.assertEqual(after,current)

    def test_exhausted_task_repair_does_not_consume_workflow_call_or_block_candidate(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            root=Path(tmp);cfg,manifest,files,_=setup(root);clients={}
            def factory(lane,config,directory):
                clients[lane]=Client(lane,broken=lane=='task');return clients[lane]
            result=learn_batch_lanes(cfg,manifest,files,root/'learning',factory)
            self.assertEqual(result['lanes']['task']['status'],'failed')
            self.assertEqual(result['lanes']['workflow']['status'],'candidate_recorded')
            self.assertEqual(len(clients['task'].inputs),2)
            self.assertEqual(len(clients['workflow'].inputs),1)
            self.assertEqual([r['lane'] for r in result['candidates']],['workflow'])
            self.assertNotIn('not json',clients['workflow'].systems[0])

    def test_scope_violation_fails_one_lane_and_other_lane_still_runs(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            root=Path(tmp);cfg,manifest,files,_=setup(root)
            result=learn_batch_lanes(cfg,manifest,files,root/'learning',
                lambda lane,config,directory:Client(lane,wrong_kind=lane=='task'))
            self.assertEqual(result['lanes']['task']['status'],'failed')
            self.assertIn('another experience kind',result['lanes']['task']['error'])
            self.assertEqual(result['lanes']['workflow']['status'],'candidate_recorded')

    def test_ablation_disables_exactly_the_removed_branch(self):
        for arm,enabled in [('without_task','workflow'),('without_collaboration','task')]:
            with self.subTest(arm=arm),tempfile.TemporaryDirectory(dir=ROOT) as tmp:
                root=Path(tmp);cfg,manifest,files,_=setup(root,arm);called=[]
                def factory(lane,config,directory):called.append(lane);return Client(lane)
                result=learn_batch_lanes(cfg,manifest,files,root/'learning',factory)
                self.assertEqual(called,[enabled])
                self.assertEqual(result['lanes'][enabled]['status'],'candidate_recorded')
                disabled='task' if enabled=='workflow' else 'workflow'
                self.assertEqual(result['lanes'][disabled]['status'],'disabled')
                self.assertFalse((root/'learning'/disabled).exists())

    def test_bad_shared_sources_fail_before_constructing_a_client(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            root=Path(tmp);cfg,manifest,files,_=setup(root)
            manifest['tasks'][0]['split']='validation'
            called=[]
            with self.assertRaisesRegex(ValueError,'held-out'):
                learn_batch_lanes(cfg,manifest,files,root/'learning',lambda *args:called.append(args))
            self.assertEqual(called,[])

    def test_retirement_and_graph_changes_cannot_cross_lanes(self):
        current={'experiences':[{'id':'task-id','kind':'task'},{'id':'collab-id','kind':'collaboration'}]}
        for lane,identifier in [('task','collab-id'),('workflow','task-id')]:
            with self.assertRaisesRegex(ValueError,'retire another lane'):
                _validate_lane_proposal(lane,{'experiences':[],'retire_ids':[identifier]},current)
        with self.assertRaisesRegex(ValueError,'cannot modify workflow'):
            _validate_lane_proposal('task',{'experiences':[],'retire_ids':[],'workflow':{}},current)

    def test_prior_context_is_loaded_once_and_unknown_charge_stays_in_its_lane(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            root=Path(tmp);cfg,manifest,files,_=setup(root);clients={};contexts=[]
            original_bytes=[path.read_bytes() for path in files]
            def command(node,op,*args):
                if op=='runtime-config' and '--learning-context' in args:contexts.append(True)
                return _command(node,op,*args)
            class UncertainClient(Client):
                def complete(self,purpose,payload):
                    self.calls[1]={'id':1,'status':'reserved','charge_cny':1.25,'shared_id':'existing-charge'}
                    self.spent=1.25
                    raise RuntimeError('unknown transport acceptance')
            def factory(lane,config,directory):
                clients[lane]=UncertainClient(lane) if lane=='task' else Client(lane)
                return clients[lane]
            with patch('python.batch_learning._command',side_effect=command):
                result=learn_batch_lanes(cfg,manifest,files,root/'learning',factory)
            self.assertEqual(len(contexts),1)
            self.assertEqual(result['lanes']['task']['meter']['calls'][0]['status'],'reserved')
            self.assertEqual(result['lanes']['task']['meter']['reserved_or_spent_cny'],1.25)
            self.assertEqual(result['lanes']['workflow']['status'],'candidate_recorded')
            self.assertEqual(result['lanes']['workflow']['meter']['actual_requests'],1)
            self.assertEqual(original_bytes,[path.read_bytes() for path in files])

    def test_global_stop_between_lanes_is_obeyed(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            root=Path(tmp);cfg,manifest,files,_=setup(root);checks=[];calls=[]
            def stop():
                checks.append(True)
                if len(checks)==4:raise RuntimeError('user stop')
            def factory(lane,config,directory):calls.append(lane);return Client(lane)
            with self.assertRaisesRegex(RuntimeError,'user stop'):
                learn_batch_lanes(cfg,manifest,files,root/'learning',factory,check_stop=stop)
            self.assertEqual(calls,['task'])


if __name__=='__main__':unittest.main()
