"""Synthetic task-end full main-graph generation; zero API/GUI."""
import copy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from test_collaboration_learning import learning, config, FakeClient
from test_workflow_learning import workflow_snapshot


def native_export(expression):
    script="import {BASE_MAIN_WORKFLOW} from './yz_source/src/main-workflow.mjs';console.log(JSON.stringify("+expression+"));"
    return json.loads(subprocess.run(['node','--input-type=module','-e',script],cwd=learning.ROOT,
        capture_output=True,text=True,check=True).stdout)


def setup(directory):
    registry=directory/'registry'
    subprocess.run(['node',str(learning.ROOT/'cli.mjs'),'init','--registry',str(registry),'--main-workflow','yes'],capture_output=True,check=True)
    current=json.loads(subprocess.run(['node',str(learning.ROOT/'cli.mjs'),'runtime-config','--registry',str(registry)],capture_output=True,text=True,check=True).stdout)
    state=workflow_snapshot();state['collaborationEvolution']=current['config']
    state['events'][2]={'type':'main_workflow_branch','step':1,'matched':False}
    return registry,state


def proposal(data,oversized=False):
    graph=copy.deepcopy(data['existing_workflow'])
    graph['max_model_requests']=65 if oversized else 64
    for node in [n for n in graph['nodes'] if n['type']=='branch'][:3]:
        node['condition']={'kind':'always'}
        node['on_true'],node['on_false']=node['on_false'],node['on_true']
    return {'experiences':[],'retire_ids':[],'reason':'Synthetic complete graph update fixture',
        'workflow':graph,'workflow_sources':[{'task_id':data['task']['taskId'],'snapshot_sha256':data['source_sha256'],
            'event_indices':[0,2],'evidence_ids':[],'outcome':'unknown'}]}


class MainWorkflowLearningTests(unittest.TestCase):
    def test_main_prompt_receives_parent_and_main_host_audit_without_clip_constraints(self):
        state=workflow_snapshot();state['collaborationEvolution']={'experiences':[],'workflow':native_export('BASE_MAIN_WORKFLOW')}
        trace=[{'event':'main_workflow_host_operation','operation':'solver'},{'event':'main_workflow_model_call','role':'solver'}]
        data=learning.build_learning_input(state,'0'*64,trace,64000)
        self.assertNotIn('workflow_clip_constraints',data)
        self.assertEqual(len(data['role_io']),2)
        system=learning._system(data,state)
        self.assertIn('main Agent orchestration',system);self.assertIn('max_model_requests',system)
        self.assertNotIn('before_solver hook',system);self.assertNotIn('workflow:null explicitly removes',system)
        self.assertNotIn('CLIP',system);self.assertNotIn('SMALL',system)
        self.assertIn('may replace its entry, nodes, conditions and edges',system)
        for rule in ('planner permits only null or "contract"', 'monitor and converter require null',
                     'max_items is an integer in 1..4', 'Include at least one solver, dispatch, yield',
                     'learning_context.hypotheses', 'Keep their historical source IDs out',
                     'cannot later count as independent evaluation'):
            self.assertIn(rule,system)

    def test_main_graph_stage_error_is_rejected_with_native_validator(self):
        state=workflow_snapshot();state['collaborationEvolution']={'experiences':[],'workflow':native_export('BASE_MAIN_WORKFLOW')}
        data=learning.build_learning_input(state,'0'*64,[],64000)
        value=proposal(data)
        self.assertEqual(learning._protocol_diagnostics(json.dumps(value),data,state,'node'),[])
        next(n for n in value['workflow']['nodes'] if n['id']=='planner_contract')['stage']='verify'
        self.assertIn('workflow: main workflow: invalid role stage',
                      learning._protocol_diagnostics(json.dumps(value),data,state,'node'))

    def test_supplied_outcome_table_explains_each_citation_without_weakening_validation(self):
        state=workflow_snapshot();state['collaborationEvolution']={'experiences':[],'workflow':native_export('BASE_MAIN_WORKFLOW')}
        state['evidence']['E2']=dict(state['evidence']['E1'])
        state['feedback']=[{'role':'monitor','step':1,'latest_action':{'evidence_id':'E1','outcome':'effective'}}]
        data=learning.build_learning_input(state,'0'*64,[],64000)
        self.assertNotIn('ORIGINAL feedback indices',learning._system(data,state))
        data['feedback']=[{'index':0,'value':state['feedback'][0]}]
        data['outcome_support']=[
            {'evidence_id':'E1','allowed_outcomes':['unknown','effective'],
             'supports':[{'outcome':'effective','feedback_index':0,'event_indices':[1]}]},
            {'evidence_id':'E2','allowed_outcomes':['unknown'],'supports':[]}]
        system=learning._system(data,state)
        self.assertIn('Feedback indices are not event indices',system)
        self.assertIn('accepted Monitor event for EACH ID',system)
        self.assertIn('may use outcome unknown and be tested later',system)
        value=proposal(data)
        source=value['workflow_sources'][0]
        source.update(event_indices=[1,2],evidence_ids=['E1'],outcome='effective')
        self.assertEqual(learning._protocol_diagnostics(json.dumps(value),data,state,'node'),[])
        source['evidence_ids'].append('E2')
        self.assertTrue(any('outcome lacks' in error
                            for error in learning._protocol_diagnostics(json.dumps(value),data,state,'node')))
        source['outcome']='unknown'
        self.assertEqual(learning._protocol_diagnostics(json.dumps(value),data,state,'node'),[])

    def test_no_main_graph_candidate_remains_a_valid_outcome(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp);registry,state=setup(directory)
            client=FakeClient(lambda _: {'experiences':[],'retire_ids':[],
                                        'reason':'No supported coordination change in this trajectory'})
            result=learning.learn_from_task(config(registry),directory,client,state)
            self.assertEqual(result['status'],'no_candidate');self.assertEqual(len(client.requests),1)
            stored=json.loads((registry/'experience-store.json').read_bytes())
            self.assertEqual(len(stored['versions']),1)

    def test_large_main_candidate_is_recorded_without_clip_report_and_stays_quarantined(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp);registry,state=setup(directory);client=FakeClient(proposal)
            result=learning.learn_from_task(config(registry),directory,client,state)
            self.assertEqual(result['status'],'candidate_recorded');self.assertFalse(result['activated'])
            self.assertNotIn('workflow_clip',result['candidate'])
            self.assertTrue(result['candidate']['quarantined']);self.assertEqual(len(client.requests),1)
            self.assertEqual(result['candidate']['workflow']['hook'],'agent_main')
            self.assertEqual(result['candidate']['workflow']['max_model_requests'],64)

    def test_over_absolute_cap_candidate_is_rejected_and_repair_exposes_native_schema_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp);registry,state=setup(directory);client=FakeClient(lambda d:proposal(d,True))
            with self.assertRaisesRegex(learning.LearningProtocolError,'invalid max_model_requests'):
                learning.learn_from_task(config(registry),directory,client,state)
            self.assertEqual(len(client.requests),2)
            self.assertIn('invalid max_model_requests',client.requests[1][1]['messages'][0]['content'])
            stored=json.loads((registry/'experience-store.json').read_bytes())
            self.assertEqual(len(stored['versions']),1)


if __name__=='__main__':unittest.main()
