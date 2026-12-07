"""Frozen main-prefix tests using native model inputs and synthetic responses."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from python.suz_agent import SUZAgent
from python.runtime import MeteredClient
from python.main_workflow_evaluation import main_preflight,run_main_local
from python.main_workflow_trace import freeze_main_trace
from test_runtime import configuration
from test_hld_critic import HldScript
from test_five_roles import screenshot
from test_main_workflow_native import main_config,ROOT,TEMP

def digest(data):return hashlib.sha256(data).hexdigest()
def freeze(source):
    files={p.relative_to(source).as_posix():digest(p.read_bytes()) for p in source.rglob('*')
        if p.is_file() and p.name!='freeze.json'}
    (source/'freeze.json').write_text(json.dumps({'files':files}),encoding='utf-8')


class MainWorkflowEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=TEMP);self.addCleanup(self.temp.cleanup)
        self.directory=Path(self.temp.name)

    def fixture(self,second_frame=False,controls=False):
        source=self.directory/'fixture';run=self.directory/'source-run';run.mkdir()
        cfg=configuration();cfg.update(structured_context=True,hld_critic=True,active_verification=True,
            adaptive_recovery=True,semantic_completion_audit=True,route_feedback=True,monitor_every=1,
            route_window=99,hld_controls=controls,collaboration_evolution=main_config())
        runtime=json.loads(subprocess.run(['node','cli.mjs','lock'],cwd=ROOT,text=True,
            capture_output=True,check=True).stdout)['sha256']
        cfg['collaboration_source_sha256']=runtime
        meter=MeteredClient(cfg,run,sender=HldScript());agent=SUZAgent(cfg,run,client=meter)
        try:
            with patch('urllib.request.urlopen',side_effect=AssertionError('no network')):
                result=agent.predict('inspect desktop',{'screenshot':screenshot()})
            self.assertEqual(result[1],['pyautogui.click(280, 140)'])
            if second_frame:
                agent.record_feedback('unknown','synthetic observation receipt, no GUI executed')
                with patch('urllib.request.urlopen',side_effect=AssertionError('no network')):
                    result=agent.predict('inspect desktop',{'screenshot':screenshot(1)})
                self.assertEqual(result[1],['DONE'])
        finally:agent.close()
        freeze_main_trace(run,'F1' if second_frame else 'F0',source)
        return {'schema_version':1,'case':{'case_id':'main-native','task_id':cfg['task_id'],'kind':'normal',
            'role':'main_workflow','intervention_scope':'main_workflow','fixture_dir':str(source),
            'expect':{'checks':[{'path':'answer.actions','equals':['pyautogui.click(280, 140)']}]}},
            'task_level':False,'arm':'baseline','version':{'id':'synthetic-baseline',
            'policy_id':cfg['collaboration_evolution']['version_id'],'experiences':[],
            'workflow':cfg['collaboration_evolution']['workflow']},'runtime_sha256':runtime,
            'output_dir':str(self.directory/'evaluation'),'budget_cny':1,'allow_live':False,
            'node':'node','base_dir':str(self.directory)}

    def output(self,request,name='evaluation'):
        output=self.directory/name;output.mkdir();request['output_dir']=str(output);return output

    def test_exact_baseline_prefix_replays_to_native_action_gate_without_models(self):
        request=self.fixture();output=self.output(request)
        result=main_preflight(request,output)
        self.assertTrue(result['original_request_equivalent']);self.assertEqual(result['model_calls'],0)
        self.assertFalse(result['stopped_on_input_change'])
        trace=json.loads((output/'main-preflight.json').read_bytes())['operations']
        self.assertTrue(any(op.get('operation_type')=='dispatch' for op in trace))

    def test_guarded_native_actions_replay_with_the_live_operation_parser(self):
        request=self.fixture(controls=True);output=self.output(request)
        result=main_preflight(request,output)
        self.assertTrue(result['original_request_equivalent']);self.assertFalse(result['stopped_on_input_change'])
        self.assertEqual(result['replayed_calls'],len(json.loads((Path(request['case']['fixture_dir'])/'main-prefix.json').read_bytes())))

    def test_changed_first_role_stops_before_reusing_archived_output(self):
        request=self.fixture();graph=copy.deepcopy(request['version']['workflow'])
        entry=next(n for n in graph['nodes'] if n['id']==graph['entry'])
        entry['condition']={'kind':'role_failed','role':'monitor'}
        changed=main_config(graph);request['version'].update(workflow=graph,policy_id=changed['version_id'])
        request['arm']='candidate';output=self.output(request)
        result=main_preflight(request,output)
        self.assertTrue(result['stopped_on_input_change']);self.assertEqual(result['replayed_calls'],0)
        self.assertEqual(result['model_calls'],0)

    def test_native_second_entry_restores_solver_history_and_completion_prefix(self):
        request=self.fixture(second_frame=True);output=self.output(request)
        request['case']['expect']['checks'][0]['equals']=['DONE']
        result=main_preflight(request,output)
        self.assertTrue(result['original_request_equivalent']);self.assertEqual(result['model_calls'],0)
        trace=json.loads((output/'main-preflight.json').read_bytes())['operations']
        self.assertTrue(any(op.get('operation_type')=='finalize' for op in trace))

    def test_synthetic_native_fixture_cannot_enter_live_evaluation(self):
        request=self.fixture();request['allow_live']=True;output=self.output(request)
        with self.assertRaises(ValueError):
            run_main_local(request,output,lambda *args:self.fail('synthetic provenance must block live meter'))

    def test_candidate_entry_can_change_at_a_verified_new_observation_boundary(self):
        request=self.fixture(second_frame=True)
        graph=copy.deepcopy(request['version']['workflow'])
        old=graph['entry'];new='new_observation_entry';graph['entry']=new
        # A semantic-preserving rename changes the entry plus all incident edges.
        # The frozen source checkpoint remains validated against its original graph.
        for node in graph['nodes']:
            for key,value in list(node.items()):
                if value==old:node[key]=new
        changed=main_config(graph)
        request['version'].update(workflow=graph,policy_id=changed['version_id'])
        request['arm']='candidate';output=self.output(request)
        result=main_preflight(request,output)
        self.assertTrue(result['original_request_equivalent'])
        self.assertEqual(result['model_calls'],0)
        trace=json.loads((output/'main-preflight.json').read_bytes())['operations']
        self.assertTrue(any(op.get('operation_type')=='finalize' for op in trace))

    def test_paid_adapter_with_fake_meter_stops_at_first_gui_boundary(self):
        request=self.fixture();output=self.output(request);meters=[]
        def meter_factory(cfg,folder):
            meter=MeteredClient(cfg,folder,sender=HldScript());meters.append(meter);return meter
        result=run_main_local(request,output,meter_factory)
        self.assertTrue(result['accepted']);self.assertEqual(result['quality_score'],1)
        local=json.loads((output/'local-result.json').read_bytes())
        self.assertTrue(local['requires_interaction']);self.assertEqual(local['gui_actions'],0)
        self.assertTrue(result['workflow']['completed'])

    def test_tampered_entry_and_missing_prefix_are_rejected_before_meter(self):
        for bad in ('entry','prefix'):
            with self.subTest(bad=bad):
                # Each source capture gets its own independent fixture directory.
                outer=self.directory;self.directory=outer/bad;self.directory.mkdir()
                try:
                    request=self.fixture();source=Path(request['case']['fixture_dir'])
                    if bad=='entry':
                        entry=json.loads((source/'main-entry.json').read_bytes());entry['frame_id']='F999'
                        (source/'main-entry.json').write_text(json.dumps(entry));freeze(source)
                    else:(source/'main-prefix.json').unlink();freeze(source)
                    output=self.output(request)
                    with self.assertRaises(ValueError):run_main_local(request,output,lambda *args:self.fail('must stop before meter'))
                finally:self.directory=outer

    def test_mismatched_baseline_request_refuses_live_meter_creation(self):
        request=self.fixture();source=Path(request['case']['fixture_dir'])
        prefix=json.loads((source/'main-prefix.json').read_bytes());prefix[0]['payload']['temperature']=.7
        (source/'main-prefix.json').write_text(json.dumps(prefix));freeze(source)
        request['allow_live']=True;output=self.output(request)
        with self.assertRaises(ValueError):
            run_main_local(request,output,lambda *args:self.fail('must stop before meter'))

    def test_fixture_source_descriptor_binds_production_entry_and_model_prefix(self):
        request=self.fixture();source=Path(request['case']['fixture_dir'])
        descriptor=json.loads((source/'freeze_source.json').read_bytes())
        self.assertEqual(descriptor['producer'],'native_main_workflow_trace')
        self.assertEqual(descriptor['task_id'],request['case']['task_id'])
        self.assertEqual(descriptor['frame_id'],'F0')
        self.assertTrue(descriptor['synthetic'])
        for name,expected in descriptor['files'].items():self.assertEqual(digest((source/name).read_bytes()),expected)
        self.assertIn('ledgers/cost-ledger.jsonl',descriptor['ledger_files'])

    def test_freezer_refuses_changed_source_prefix_and_unfinished_calls(self):
        request=self.fixture();run=self.directory/'source-run';trace=run/'main-workflow-traces'/'F0'
        prefix=json.loads((trace/'main-prefix.json').read_bytes());prefix[0]['output']='changed'
        (trace/'main-prefix.json').write_text(json.dumps(prefix))
        with self.assertRaisesRegex(ValueError,'does not match'):
            freeze_main_trace(run,'F0',self.directory/'changed-fixture')
        status=json.loads((trace/'trace-status.json').read_bytes());status['completed']=False
        (trace/'trace-status.json').write_text(json.dumps(status))
        with self.assertRaisesRegex(ValueError,'not a complete'):
            freeze_main_trace(run,'F0',self.directory/'unfinished-fixture')

if __name__=='__main__':unittest.main()
