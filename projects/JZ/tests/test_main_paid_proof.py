"""Paid-entry guards exercised offline; no model or environment is instantiated."""
import base64
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from test_evaluation_runner import ROOT,TEMP,BASE,IMAGE,runner
from python.main_workflow_evaluation import prepare_main_input,validate_paid_main_request

def compact_hash(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def request(directory):
    return {'schema_version':1,'case':{'case_id':'main-proof','task_id':'main-proof-task','kind':'failure',
        'role':'main_workflow','intervention_scope':'main_workflow','fixture_dir':str(directory/'fixture'),
        'expect':{'checks':[{'path':'answer.actions','equals':['DONE']}]}},
        'task_level':False,'arm':'candidate','version':{'id':'a'*64,'policy_id':'b'*64,'experiences':[],
        'workflow':{'hook':'agent_main'}},'runtime_sha256':'c'*64,'output_dir':str(directory/'output'),
        'budget_cny':1,'allow_live':True,'node':'node','base_dir':str(directory)}

class MainPaidProofTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=TEMP);self.addCleanup(self.temp.cleanup)
        self.directory=Path(self.temp.name)

    def test_default_live_entry_without_proof_never_enters_runner(self):
        req=request(self.directory)
        with patch('python.main_workflow_evaluation.run_main_local',side_effect=AssertionError('paid runner must not start')) as entry:
            with self.assertRaisesRegex(ValueError,'coverage|proof'):
                runner.evaluate(req)
            entry.assert_not_called()
        accounting=json.loads((Path(req['output_dir'])/'accounting.json').read_bytes())
        self.assertEqual(accounting,{'settled':True,'cost':0,'calls':0})

    def test_default_live_task_entry_needs_proof_before_environment_launch(self):
        req=request(self.directory);req['task_level']=True
        req['case'].update(interaction_authorized=True,environment={'provider_name':'docker','path_to_vm':'unused'})
        with patch.object(runner,'run_task_case',side_effect=AssertionError('GUI runner must not start')) as entry:
            with self.assertRaisesRegex(ValueError,'coverage|proof'):
                runner.evaluate(req)
            entry.assert_not_called()

    def test_coverage_hash_mismatch_rejects_before_proof_subprocess(self):
        req=request(self.directory);proof=self.directory/'coverage.json';proof.write_text('{}')
        req.update(main_coverage={'path':str(proof),'sha256':'0'*64},parent_version=copy.deepcopy(req['version']))
        with patch('python.main_workflow_evaluation.subprocess.run',side_effect=AssertionError('no subprocess expected')):
            with self.assertRaisesRegex(ValueError,'changed'):
                validate_paid_main_request(req)

    def test_baseline_cannot_claim_an_unrelated_parent(self):
        req=request(self.directory);req['arm']='baseline'
        proof=self.directory/'coverage.json';proof.write_text('{}')
        parent=copy.deepcopy(req['version']);parent['id']='d'*64
        req.update(main_coverage={'path':str(proof),'sha256':hashlib.sha256(proof.read_bytes()).hexdigest()},parent_version=parent)
        with self.assertRaisesRegex(ValueError,'parent'):
            validate_paid_main_request(req)

    def test_parent_without_coverage_is_not_a_valid_evaluation_request(self):
        req=request(self.directory);req['parent_version']=copy.deepcopy(req['version'])
        with self.assertRaisesRegex(ValueError,'invalid evaluation request'):
            runner.validate_request(req)

    def frozen_graph_fixture(self):
        g=json.loads(subprocess.run(['node','--input-type=module','-e',
            "import {BASE_MAIN_WORKFLOW} from './yz_source/src/main-workflow.mjs';console.log(JSON.stringify(BASE_MAIN_WORKFLOW));"],
            cwd=ROOT,capture_output=True,text=True,check=True).stdout)
        req=request(self.directory);req['allow_live']=False;req['version']['workflow']=copy.deepcopy(g)
        source=self.directory/'fixture';source.mkdir();(source/'frames').mkdir()
        state={'taskId':'main-proof-task','instruction':'Inspect editor','current':'F0','step':0,'halted':None,
               'pendingAction':None,'frames':[{'id':'F0','step':0}],'transientFrames':[],
               'collaborationEvolution':{'workflow':g}}
        entry={'schema_version':1,'boundary':'before_main_entry','task_id':state['taskId'],'frame_id':'F0',
               'solver_history':{'actions':[],'cots':[],'observation_frames':[]}}
        values={'controller.json':state,'config.json':BASE,'main-entry.json':entry,
                'main-prefix.json':[{'role':'solver','payload':{},'output':'synthetic archive'}]}
        for name,value in values.items():(source/name).write_text(json.dumps(value))
        (source/'frames/F0.png').write_bytes(base64.b64decode(IMAGE))
        files={str(p.relative_to(source)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest()
               for p in source.rglob('*') if p.is_file()}
        (source/'freeze.json').write_text(json.dumps({'files':files}))
        output=Path(req['output_dir']);output.mkdir()
        return req,output,g

    def test_large_valid_request_budget_change_is_allowed(self):
        req,output,g=self.frozen_graph_fixture()
        req['version']['workflow']['max_model_requests']=64
        prepare_main_input(req,output)
        proof=json.loads((output/'validated-workflow.json').read_bytes())
        self.assertEqual(proof['max_model_requests'],64)

    def test_absolute_request_limit_still_rejects_before_any_model(self):
        req,output,g=self.frozen_graph_fixture()
        req['version']['workflow']['max_model_requests']=65
        with self.assertRaisesRegex(ValueError,'invalid main workflow update'):
            prepare_main_input(req,output)
        self.assertFalse((output/'validated-workflow.json').exists())

    def test_frozen_main_graph_is_validated_without_relative_change_limits(self):
        req,output,g=self.frozen_graph_fixture()
        prepared=prepare_main_input(req,output)
        proof=json.loads((output/'validated-workflow.json').read_bytes())
        self.assertEqual(prepared['state']['collaborationEvolution']['workflow'],g)
        self.assertEqual(proof,g)

if __name__=='__main__':unittest.main()
