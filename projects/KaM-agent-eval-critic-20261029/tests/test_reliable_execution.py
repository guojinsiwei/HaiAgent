"""Offline contract and multi-step tests against real worker/bridge code."""
import ast,copy,hashlib,importlib.util,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from python.actions import is_observation_only
from python.gui_normalize import normalize_response,normalize_code
from python.gui_sync import ObservationGate,agent_observation
from python.answer_artifact import proposed_answer
from python.outcomes import classify
from python.suz_agent import SUZAgent
from python.runtime import MeteredClient
from test_runtime import configuration,response
from test_planner_evidence import PlannerScript
from test_five_roles import screenshot

class ReliableExecutionTests(unittest.TestCase):
    def test_recorded_188_and_14_answer_sentinels_are_lowered_without_changing_answers(self):
        for answer in ['365.42','0']:
            raw='FINAL_ANSWER_JSON: '+json.dumps(dict(task_type='RETRIEVE',status='SUCCESS',retrieved_data=[answer]))+'\n## Code:\n```python\ncomputer.terminate(status="success", answer="'+answer+'")\n```'
            normalized=normalize_response(raw)
            self.assertIn('computer.terminate(status="success")',normalized)
            self.assertEqual(proposed_answer(raw),proposed_answer(normalized))
            with self.assertRaises(ValueError):normalize_response(raw.replace('answer="'+answer+'"','answer="wrong"'))
    def test_answer_only_channel_excludes_subjective_summary_and_extraneous_fields(self):
        self.assertEqual(proposed_answer('I succeeded!'),None)
        raw='I_SUCCEEDED_SENTINEL\nFINAL_ANSWER_JSON: {"task_type":"RETRIEVE","status":"SUCCESS","retrieved_data":[0],"extra":"I_SUCCEEDED_SENTINEL"}'
        self.assertNotIn('I_SUCCEEDED',json.dumps(proposed_answer(raw)))
    def test_214_mixed_wait_normalizes_to_safe_wait_without_replay(self):
        result=normalize_code("pyautogui.press('enter')\ncomputer.wait()")
        self.assertEqual(result.count("press('enter')"),1);self.assertIn('sleep(2)',result)
        self.assertFalse(is_observation_only([result]));self.assertTrue(is_observation_only(['WAIT']))
        self.assertFalse(is_observation_only(["pyautogui.hotkey('ctrl','s')"]))
    def test_real_staged_web_worker_preserves_post_action_frames_through_ten_iterations(self):
        spec=importlib.util.spec_from_file_location('stage_worker',Path('scripts/stage_web_worker.py'))
        stage=importlib.util.module_from_spec(spec);spec.loader.exec_module(stage)
        with tempfile.TemporaryDirectory() as root:
            dest=Path(root)/'new-release';stage.stage(dest)
            tree=ast.parse((dest/'web_worker.py').read_text())
            loop=next(n for n in ast.walk(tree) if isinstance(n,ast.For) and ast.unparse(n.iter)=='range(agent.max_steps)')
            clock=[0.];observed=[]
            class Env:
                n=0
                def step(self,action,pause=0):self.n+=1;return {'screenshot':screenshot(self.n)},0,False,{}
                def get_screenshot(self):return screenshot(self.n)
            class Agent:
                max_steps=10
                def predict(self,intent,obs,step_idx=0):observed.append(copy.deepcopy(obs));return '', ['WAIT'],{}
                def record_feedback(self,*args):pass
            class Gate:
                enabled=True
                def step(self,env,action,obs):
                    new,*rest=env.step(action)
                    new.update(observation_sync={'sequence':env.n},transient_keyframes=[{'step':env.n,'base64':'fixture'}])
                    return new,*rest
            env=Env();agent=Agent();scope=dict(agent=agent,env=env,obs={'screenshot':screenshot(0)},
                spec={'intent':'fixture'},out=Path(root),observation_gate=Gate(),agent_observation=agent_observation,steps=0)
            exec(compile(ast.Module(body=[loop],type_ignores=[]),'staged-worker-loop','exec'),scope)
            self.assertEqual(len(observed),10)
            for i in range(1,10):
                self.assertEqual(observed[i]['transient_keyframes'][0]['step'],i)
                self.assertEqual(observed[i]['observation_sync']['sequence'],i)
            with self.assertRaises(FileExistsError):stage.stage(dest)
    def test_real_bridge_delayed_completion_uses_one_verdict_and_returns_done(self):
        class Script(PlannerScript):
            def __init__(self):super().__init__();self.did_wait=False
            def __call__(self,payload):
                result=super().__call__(payload)
                if self.calls[-1]['role']=='solver' and self.solver_count==2:
                    return response('## Thought:\nWaiting for render\n## Action:\nWait\n```python\ncomputer.wait()\n```')
                return result
        with tempfile.TemporaryDirectory() as root:
            cfg=configuration();cfg.update(hld_critic=True,reliable_evidence=True,planner_contract=True,adaptive_recovery=True,
                active_verification=True,route_feedback=True,monitor_every=99,route_window=99,external_vlm_adapter=True)
            script=Script();meter=MeteredClient(cfg,root,sender=script);a=SUZAgent(cfg,root,client=meter)
            try:
                with patch('urllib.request.urlopen',side_effect=AssertionError('forbid paid calls')):
                    a.predict('inspect desktop',{'screenshot':screenshot(0)})
                    a.predict('inspect desktop',{'screenshot':screenshot(1)})
                    result=a.predict('inspect desktop',{'screenshot':screenshot(2)})
                self.assertEqual(result[1],['DONE']);self.assertEqual(len(script.verdicts),1)
                self.assertEqual(a.bridge.call('snapshot')['evidence']['E2']['observation_origin'],'E1')
            finally:a.close()

    def test_real_sampling_worker_loop_bridge_and_critic_receive_disappeared_toast(self):
        clock=[0.];base=screenshot(0);toast=screenshot(1)
        class Env:
            action_at=None
            calls=0
            def step(self,action,pause=0):
                self.calls+=1;self.action_at=clock[0];return {'screenshot':base},0,False,{}
            def get_screenshot(self):
                elapsed=clock[0]-(self.action_at or 0)
                return toast if self.action_at is not None and .4<=elapsed<1.0 else base
        class OCR:
            def inspect(self,raw):return dict(status='ok',source_sha256=hashlib.sha256(raw).hexdigest(),
                loading_hint=False,text='desktop change saved' if raw==toast else 'desktop',interruptions=[])
        with tempfile.TemporaryDirectory() as root:
            cfg=configuration();cfg.update(hld_critic=True,reliable_evidence=True,planner_contract=True,adaptive_recovery=True,
                active_verification=True,route_feedback=True,monitor_every=99,route_window=99,
                gui_sync={'enabled':True,'keyframes':True})
            script=PlannerScript();meter=MeteredClient(cfg,root,sender=script);agent=SUZAgent(cfg,root,client=meter)
            env=Env();gate=ObservationGate(cfg,root,clock=lambda:clock[0],sleep=lambda t:clock.__setitem__(0,clock[0]+t),ocr=OCR())
            tree=ast.parse(Path('integrations/webarena_verified/web_worker.py').read_text())
            loop=next(n for n in ast.walk(tree) if isinstance(n,ast.For) and ast.unparse(n.iter)=='range(agent.max_steps)')
            scope=dict(agent=agent,env=env,obs={'screenshot':base},spec={'intent':'inspect desktop'},out=Path(root),
                observation_gate=gate,agent_observation=agent_observation,steps=0,extract_answer=lambda raw:None)
            try:
                with patch('urllib.request.urlopen',side_effect=AssertionError('no network')):
                    exec(compile(ast.Module(body=[loop],type_ignores=[]),'real-worker-loop','exec'),scope)
                self.assertEqual(scope['actions'],['DONE']);self.assertEqual(env.calls,1)
                state=agent.bridge.call('snapshot');self.assertEqual(len(state['transientFrames']),1)
                frame=state['transientFrames'][0];self.assertEqual(frame['evidence_id'],'E1')
                self.assertEqual(frame['sha256'],hashlib.sha256(toast).hexdigest())
                self.assertTrue(any(f['id']==frame['id'] for f in script.verdicts[0]['visual']['frames']))
                self.assertEqual((Path(root)/'frames'/(frame['id']+'.png')).read_bytes(),toast)
                self.assertEqual(len(script.verdicts),1);self.assertEqual(len(meter.calls),len(script.calls))
            finally:agent.close()

    def test_repeated_unusable_completion_is_a_protocol_fault_without_automatic_wait_or_accept(self):
        with tempfile.TemporaryDirectory() as root:
            cfg=configuration();cfg.update(hld_critic=True,reliable_evidence=True,planner_contract=True,adaptive_recovery=True,
                active_verification=True,route_feedback=True,monitor_every=99,route_window=99)
            script=PlannerScript(mismatch=True);agent=SUZAgent(cfg,root,client=MeteredClient(cfg,root,sender=script))
            try:
                agent.predict('inspect desktop',{'screenshot':screenshot(0)})
                result=agent.predict('inspect desktop',{'screenshot':screenshot(1)})
                self.assertEqual(result[1],['FAIL']);self.assertIn('critic_recovery_protocol',result[2]['suz_status'])
                self.assertEqual(classify({'agent_status':result[2]['suz_status']}),'engineering_failure')
                state=agent.bridge.call('snapshot');self.assertEqual(len(state['transitions']),1)
                self.assertIsNone(state['pendingAction']);self.assertNotEqual(state['verification']['phase'],'verified')
                self.assertTrue((Path(root)/'controller.json').exists())
            finally:agent.close()

    def test_missing_web_answer_cannot_reach_successful_critic_submission(self):
        with tempfile.TemporaryDirectory() as root:
            cfg=configuration();cfg.update(hld_critic=True,reliable_evidence=True,planner_contract=True,adaptive_recovery=True,
                active_verification=True,route_feedback=True,monitor_every=99,route_window=99,require_final_answer=True)
            script=PlannerScript();agent=SUZAgent(cfg,root,client=MeteredClient(cfg,root,sender=script))
            try:
                agent.predict('inspect desktop',{'screenshot':screenshot(0)})
                result=agent.predict('inspect desktop',{'screenshot':screenshot(1)})
                self.assertEqual(result[1],['FAIL']);self.assertEqual(len(script.verdicts),0)
            finally:agent.close()

if __name__=='__main__':unittest.main()
