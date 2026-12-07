"""Native Node/controller retrieval probe; synthetic archive, zero API/GUI."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

EXP = Path(__file__).resolve().parent
RUNTIME = EXP.parent / 'JZ'
sys.path.insert(0, str(RUNTIME / 'tests'))
from test_evaluation_runner import BASE, IMAGE, ControllerBridge, refresh_fixture
from python.main_workflow_evaluation import main_preflight


class NativeExposureTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=EXP)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def run_probe(self, signal='editor', kind='task'):
        script = """
import {validateMainWorkflow} from './yz_source/src/main-workflow.mjs';
import {experienceId,configId} from './yz_source/src/collaboration-experience.mjs';
import {sourceLock} from './lib/source-lock.mjs';
let s='';for await(const chunk of process.stdin)s+=chunk;const q=JSON.parse(s);
const workflow=validateMainWorkflow({schema_version:1,hook:'agent_main',entry:'planner',
 max_steps:16,max_role_calls:4,max_solver_calls:2,max_model_requests:8,nodes:[
 {id:'planner',type:'role',role:'planner',stage:null,on_success:'solver',on_failure:'solver'},
 {id:'solver',type:'solver',on_action:'dispatch',on_done:'final',on_fail:'final',on_error:'end'},
 {id:'dispatch',type:'dispatch',on_success:'wait',on_failure:'end'},
 {id:'wait',type:'yield',next:'planner'},
 {id:'final',type:'finalize',mode:'success',on_success:'end',on_failure:'end'},
 {id:'end',type:'end'}]});
const row={kind:q.kind,condition:'Inspect an editor',avoid_when:'Different application',
 lesson:'Verify the visible editor setting',signals:[q.signal],
 roles:{planner:'Inspect the editor setting',solver:'Verify the changed setting',monitor:'Check the visible result'}};
const experiences=[{id:experienceId(row),...row}];
console.log(JSON.stringify({workflow,experiences,baseline:configId([],null,workflow),
 candidate:configId(experiences,null,workflow),runtime:sourceLock('.').sha256}));
"""
        values = json.loads(subprocess.run(['node', '--input-type=module', '-e', script], cwd=RUNTIME,
            input=json.dumps({'kind': kind, 'signal': signal}), capture_output=True, text=True, check=True).stdout)
        fixture = self.root / 'fixture'; fixture.mkdir()
        cfg = {**BASE, 'active_verification': True,
               'collaboration_evolution': {'schema_version': 1, 'mode': 'enforce',
                   'version_id': values['baseline'], 'experiences': [], 'workflow': values['workflow']}}
        (fixture / 'config.json').write_text(json.dumps(cfg))
        bridge = ControllerBridge(fixture, 'native-exposure-test', 'Inspect the editor', cfg)
        try:
            bridge.call('observe', value={'base64': IMAGE})
            state = bridge.call('snapshot')
            bridge.call('context', role='converter')
            bridge.call('apply', role='converter', value={
                'current_state': {'frame_id': state['current'], 'app': 'Synthetic Editor',
                                  'surface': 'menu', 'visible_facts': ['Editor menu'], 'unknowns': []},
                'transitions': [], 'segments': []})
            bridge.call('recover', kind='contract', reason='Synthetic fixture retains the original task')
            state = bridge.call('snapshot')
        finally:
            bridge.close()
        frame = state['current']
        entry = {'schema_version': 1, 'boundary': 'before_main_entry', 'task_id': state['taskId'],
                 'frame_id': frame, 'solver_history': {'actions': [], 'cots': [], 'observation_frames': []}}
        (fixture / 'main-entry.json').write_text(json.dumps(entry))
        # Candidate probe stops before the first new request. This archive is
        # deliberately synthetic and allow_live=False; it can never enter paid evaluation.
        (fixture / 'main-prefix.json').write_text(json.dumps([{'role': 'planner', 'payload': {}, 'output': '{}'}]))
        refresh_fixture(fixture)
        output = self.root / 'output'; output.mkdir()
        request = {'schema_version': 1, 'case': {'case_id': 'native-exposure', 'task_id': state['taskId'],
            'kind': 'normal', 'role': 'main_workflow', 'intervention_scope': 'main_workflow',
            'fixture_dir': str(fixture), 'expect': {'checks': [{'path': 'state.halted', 'equals': None}]}},
            'task_level': False, 'arm': 'candidate',
            'version': {'id': 'a' * 64, 'policy_id': values['candidate'],
                        'experiences': values['experiences'], 'workflow': values['workflow']},
            'runtime_sha256': values['runtime'], 'output_dir': str(output), 'budget_cny': 1,
            'allow_live': False, 'node': 'node', 'base_dir': str(self.root)}
        result = main_preflight(request, output)
        artifact = json.loads((output / 'main-preflight.json').read_bytes())
        return result, artifact, values['experiences'][0]['id']

    def test_native_task_retrieval_records_actual_delivery_and_role(self):
        result, artifact, identity = self.run_probe()
        self.assertEqual((result['model_calls'], result['gui_actions']), (0, 0))
        self.assertTrue(result['stopped_on_input_change'])
        rows = [row for row in artifact['retrieval_exposures'] if row.get('delivered')]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['role'], 'planner')
        self.assertEqual(rows[0]['experience_ids'], [identity])
        self.assertIn('editor', rows[0]['retrieval_query'].lower())
        self.assertTrue(artifact['operations'][-1].get('input_change'))

    def test_native_unmatched_task_lesson_records_zero_delivered(self):
        result, artifact, identity = self.run_probe(signal='spreadsheet')
        self.assertTrue(artifact['retrieval_exposures'])
        self.assertFalse(any(row.get('delivered') for row in artifact['retrieval_exposures']))
        self.assertTrue(all(identity not in row['experience_ids'] for row in artifact['retrieval_exposures']))

    def test_native_collaboration_lesson_never_enters_task_retrieval(self):
        result, artifact, identity = self.run_probe(kind='collaboration')
        self.assertTrue(artifact['retrieval_exposures'])
        self.assertFalse(any(row.get('delivered') for row in artifact['retrieval_exposures']))


if __name__ == '__main__':
    unittest.main()
