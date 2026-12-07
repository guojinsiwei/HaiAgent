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
