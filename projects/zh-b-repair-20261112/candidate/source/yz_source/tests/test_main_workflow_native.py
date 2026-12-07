"""Full main graph, real OpenCUA parser/Node controller, synthetic models only."""
import copy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from python.suz_agent import SUZAgent
from python.runtime import MeteredClient,RunStop
from python.main_workflow_trace import freeze_main_trace
from test_runtime import configuration,response
from test_five_roles import screenshot
from test_hld_critic import HldScript
from test_role_upgrade import UpgradeScript
from test_planner_evidence import PlannerScript
from test_route_execution import RouteScript
from python.goal_policy import CONTRACT_REVIEW
from test_external_critic import Script as ExternalScript
from python.agent_eval_critic import BACKEND

ROOT=Path(__file__).resolve().parents[2]
TEMP=ROOT/'.test-tmp';TEMP.mkdir(exist_ok=True)

def main_config(graph=None):
    script="import {BASE_MAIN_WORKFLOW} from './yz_source/src/main-workflow.mjs';import {configId} from './yz_source/src/collaboration-experience.mjs';let s='';for await(const c of process.stdin)s+=c;const g=s?JSON.parse(s):BASE_MAIN_WORKFLOW;console.log(JSON.stringify({graph:g,id:configId([],null,g)}));"
    result=subprocess.run(['node','--input-type=module','-e',script],cwd=ROOT,
        input=json.dumps(graph) if graph is not None else '',text=True,capture_output=True,check=True)
    value=json.loads(result.stdout)
    return {'schema_version':1,'mode':'enforce','version_id':value['id'],'experiences':[],'workflow':value['graph']}

class MainWorkflowNativeTests(unittest.TestCase):
    def agent(self,directory,script,graph=None,**overrides):
        cfg=configuration();cfg.update(structured_context=True,hld_critic=True,active_verification=True,
            adaptive_recovery=True,semantic_completion_audit=True,route_feedback=True,monitor_every=1,
            route_window=99,collaboration_evolution=main_config(graph));cfg.update(overrides)
        cfg['collaboration_source_sha256']=json.loads(subprocess.run(['node','cli.mjs','lock'],cwd=ROOT,
            text=True,capture_output=True,check=True).stdout)['sha256']
        meter=MeteredClient(cfg,directory,sender=script)
        agent=SUZAgent(cfg,directory,client=meter);self.addCleanup(agent.close)
        # Re-entering any old orchestration helper would prove the graph is not
        # the main scheduler. Native role/Solver capability methods stay intact.
        for name in ('_hld_prediction','_hld_prediction_cycle','_adaptive_prediction','_active_prediction',
                     '_review_active_completion','_review_shared_checks','_hld_review'):
            setattr(agent,name,lambda *args,_name=name,**kwargs:self.fail('legacy orchestration invoked: '+_name))
        return agent,meter

    def step(self,agent,index=0):
        with patch('urllib.request.urlopen',side_effect=AssertionError('no real API')):
            value=agent.predict('inspect desktop',{'screenshot':screenshot(index)})
        agent.record_feedback('unknown','synthetic screenshot receipt, no real GUI')
        return value

    def test_graph_runs_full_native_action_feedback_completion_cycle(self):
        with tempfile.TemporaryDirectory(dir=TEMP) as directory:
            script=HldScript();agent,meter=self.agent(directory,script)
            first=self.step(agent)
            self.assertEqual(first[1],['pyautogui.click(280, 140)'])
            mid=agent.bridge.call('snapshot')
            self.assertIsNotNone(mid['pendingAction'])
            self.assertEqual(mid['mainWorkflowExecution']['status'],'waiting_observation')
            final=self.step(agent,1)
            self.assertEqual(final[1],['DONE'])
            state=agent.bridge.call('snapshot')
            self.assertEqual(state['halted'],'visually_accepted')
            candidate=json.loads((Path(directory)/'completion-candidate.json').read_text())
            submission=json.loads((Path(directory)/'completion-submission.json').read_text())
            self.assertEqual(submission['response'],final[0])
            self.assertEqual(candidate['response'],submission['response'])
            self.assertFalse(candidate['submitted']);self.assertTrue(submission['verified'])
            self.assertIsNone(submission['official_success'])
            self.assertEqual(len(state['transitions']),1)
            self.assertEqual(len(meter.calls),len(script.calls))
            self.assertTrue(any(row['role']=='monitor' for row in script.calls))
            trace=Path(directory)/'main-workflow-traces'/'F1'
            entry=json.loads((trace/'main-entry.json').read_bytes())
            self.assertEqual(entry['solver_history']['observation_frames'],['F0'])
            self.assertEqual(len(entry['solver_history']['actions']),1)
            frozen=Path(directory)/'frozen-second-frame'
            freeze_main_trace(directory,'F1',frozen)
            self.assertTrue((frozen/'freeze_source.json').is_file())

    def test_rejected_critic_never_reaches_success_gate(self):
        with tempfile.TemporaryDirectory(dir=TEMP) as directory:
            script=HldScript(mismatch=True);agent,meter=self.agent(directory,script)
            self.step(agent);last=self.step(agent,1)
            self.assertNotEqual(last[1],['DONE'])
            state=agent.bridge.call('snapshot')
            self.assertFalse((state.get('review') or {}).get('accepted',False))
            self.assertNotEqual(state['halted'],'visually_accepted')

    def test_main_graph_can_remove_original_periodic_monitor_call(self):
        baseline=main_config()['workflow'];candidate=copy.deepcopy(baseline)
        watch=next(n for n in candidate['nodes'] if n['type']=='branch' and n['condition']=={'kind':'scheduled','role':'monitor'})
        # A false branch with the original outgoing paths keeps the graph valid,
        # while the chosen path skips ordinary monitoring. Native required
        # route-review constraints remain enforced by runtime admission.
        watch['condition']={'kind':'role_failed','role':'converter'}
        counts=[]
        for graph in (baseline,candidate):
            with tempfile.TemporaryDirectory(dir=TEMP) as directory:
                script=HldScript();agent,_=self.agent(directory,script,graph)
                self.step(agent);self.step(agent,1)
                counts.append(sum(row['role']=='monitor' for row in script.calls))
        self.assertGreater(counts[0],counts[1])

    def test_main_model_limit_stops_without_completion(self):
        graph=main_config()['workflow'];graph['max_model_requests']=2
        with tempfile.TemporaryDirectory(dir=TEMP) as directory:
            script=HldScript();agent,meter=self.agent(directory,script,graph)
            result=self.step(agent)
            self.assertNotEqual(result[1],['DONE'])
            self.assertLessEqual(len(meter.calls),2)

    def test_non_hld_graph_uses_explicit_check_audit_review_nodes(self):
        with tempfile.TemporaryDirectory(dir=TEMP) as directory:
            script=UpgradeScript();agent,meter=self.agent(directory,script,hld_critic=False)
            result=None
            for i in range(4):
                result=self.step(agent,i)
                if result[1] in (['DONE'],['FAIL']):break
            self.assertEqual(result[1],['DONE'])
            stages=[row['context']['stage'] for row in script.calls if row['role']=='critic']
            self.assertIn('check',stages);self.assertIn('audit',stages);self.assertIn('review',stages)

    def test_goal_contract_atomic_review_is_counted_in_actual_request_cap(self):
        class GoalScript(PlannerScript):
            def __call__(self,payload):
                if payload['messages'][0]['content']==CONTRACT_REVIEW:
                    ctx=json.loads(payload['messages'][1]['content'][0]['text'])
                    self.calls.append({'role':'critic','context':ctx,'payload':copy.deepcopy(payload)})
                    return response(json.dumps({'decision':'accept','reason':'Task requirements preserved',
                        'obligations':ctx['untrusted_candidate']['obligations']}))
                return super().__call__(payload)
        with tempfile.TemporaryDirectory(dir=TEMP) as directory:
            script=GoalScript();agent,meter=self.agent(directory,script,goal_policy_v061=True,
                planner_contract=True,reliable_evidence=True,hld_controls=True)
            result=self.step(agent)
            self.assertEqual(result[1],['pyautogui.click(280, 140)'])
            self.assertTrue(any(row['payload']['messages'][0]['content']==CONTRACT_REVIEW for row in script.calls))
            count=sum(agent._main_model_counts.values())
            self.assertEqual(count,len(meter.calls));self.assertEqual(count,len(script.calls))
            final=self.step(agent,1)
            self.assertEqual(final[1],['DONE'])

    def test_external_critic_uses_same_actual_request_guard(self):
        with tempfile.TemporaryDirectory(dir=TEMP) as directory:
            script=ExternalScript()
            original=script.__class__.__call__
            class ReviewedExternal(ExternalScript):
                def __call__(self,payload):
                    if payload['messages'][0]['content']==CONTRACT_REVIEW:
                        ctx=json.loads(payload['messages'][1]['content'][0]['text'])
                        return response(json.dumps({'decision':'accept','reason':'preserved task','obligations':ctx['untrusted_candidate']['obligations']}))
                    return super().__call__(payload)
            script=ReviewedExternal();agent,meter=self.agent(directory,script,critic_backend=BACKEND,
                planner_contract=True,reliable_evidence=True)
            self.step(agent)
            final=self.step(agent,1)
            self.assertEqual(final[1],['DONE'])
            self.assertEqual(sum(agent._main_model_counts.values()),len(meter.calls))
            self.assertEqual(agent.external_critic.meter,meter)

    def test_unknown_transport_stops_without_replay_and_preserves_reservation(self):
        sent=[]
        def uncertain(payload):
            sent.append(payload);raise RunStop('unknown transport acceptance')
        with tempfile.TemporaryDirectory(dir=TEMP) as directory:
            agent,meter=self.agent(directory,uncertain)
            result=self.step(agent)
            self.assertEqual(result[1],['FAIL']);self.assertEqual(len(sent),1)
            self.assertEqual(len(meter.calls),1);self.assertEqual(meter.calls[1]['status'],'reserved')
            state=agent.bridge.call('snapshot');self.assertIsNone(state['pendingAction'])
            self.step(agent,1);self.assertEqual(len(sent),1)
            trace=Path(directory)/'main-workflow-traces'/'F0'
            status=json.loads((trace/'trace-status.json').read_bytes())
            self.assertEqual(status['failed_requests'],1);self.assertFalse(status['completed'])
            with self.assertRaises(ValueError):freeze_main_trace(directory,'F0',Path(directory)/'cannot-replay')

    def test_native_route_execution_waits_for_observation_and_monitor_reviews(self):
        with tempfile.TemporaryDirectory(dir=TEMP) as directory:
            script=RouteScript();agent,meter=self.agent(directory,script,hld_critic=False,
                route_execution=True,route_feedback=False,semantic_completion_audit=False,
                monitor_every=99,route_window=2)
            for frame in range(6):
                result=self.step(agent,frame)
                self.assertNotEqual(result[1],['FAIL'],result)
            state=agent.bridge.call('snapshot')
            self.assertEqual(state['routeExecution']['counts']['implemented'],1,state['routeExecution'])
            self.assertEqual(state['routeExecution']['counts']['supported'],1)
            self.assertEqual([row['context']['frame_id'] for row in script.role_calls('monitor')],['F3','F4','F5'])
            self.assertEqual(len(meter.calls),len(script.calls))

if __name__=='__main__':unittest.main()
