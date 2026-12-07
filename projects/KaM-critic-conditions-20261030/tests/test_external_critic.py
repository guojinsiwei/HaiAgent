"""Pinned native evaluator + KM adapter + actual Node gate; no live model calls."""
import copy,json,tempfile,unittest,base64,hashlib,importlib.util
from pathlib import Path
from unittest.mock import patch
from python.agent_eval_critic import AgentEvalCritic,upstream_evaluator,BACKEND,BLOBS,ROOT
from python.suz_agent import SUZAgent
from python.runtime import MeteredClient,RunStop
from test_runtime import configuration,response
from test_planner_evidence import PlannerScript
from test_five_roles import screenshot

def config(**kw):
    cfg=configuration();cfg.update(hld_critic=True,reliable_evidence=True,planner_contract=True,
        adaptive_recovery=True,active_verification=True,route_feedback=True,monitor_every=99,
        route_window=99,critic_backend=BACKEND,solver_model='glm-5.3-flash',role_model='glm-5.3-flash')
    cfg.update(kw);return cfg

class Script(PlannerScript):
    def __init__(self,kind='normal',**kw):super().__init__(**kw);self.kind=kind;self.external=[]
    def __call__(self,payload):
        if 'KM adaptation of Agent-Eval-Refine' not in payload['messages'][0]['content']:
            return super().__call__(payload)
        self.external.append(copy.deepcopy(payload))
        text=next(x['text'] for x in payload['messages'][1]['content']
            if x.get('type')=='text' and x['text'].startswith('KM objective evidence bundle:\n'))
        ctx=json.loads(text.split('\n',1)[1]);shim=copy.deepcopy(payload)
        shim['messages'][1]['content'][0]={'type':'text','text':json.dumps(ctx)}
        result=super().__call__(shim)
        self.calls[-1]['payload']=copy.deepcopy(payload)
        obj=json.loads(result['choices'][0]['message']['content'])
        if self.kind=='status_only':return response('Thoughts: done\nStatus: "success"')
        if self.kind=='bad_first' and len(self.external)==1:return response('{}')
        obj['evaluation_status']={'accept':'success','revise':'failure','insufficient':'uncertain'}.get(obj.get('decision'),'uncertain')
        if self.kind=='contradiction':obj['evaluation_status']='failure'
        if self.kind=='forged' and obj.get('assessments'):obj['assessments'][-1]['evidence_ids']=['E999']
        if self.kind=='retrieve_once' and len(self.external)==1:
            obj={'decision':'retrieve','evaluation_status':'retrieve','frame_ids':['F1'],'reason':'Inspect archived target details'}
        return response(json.dumps(obj))

class ExternalCriticTests(unittest.TestCase):
    def setUp(self):
        self.network=patch('urllib.request.urlopen',side_effect=AssertionError('No external network in offline test'))
        self.network.start();self.addCleanup(self.network.stop)
    def agent(self,root,script,**kw):
        cfg=config(**kw);meter=MeteredClient(cfg,root,sender=script)
        agent=SUZAgent(cfg,root,client=meter);self.addCleanup(agent.close)
        return agent,meter
    def complete(self,agent):
        agent.predict('inspect desktop',{'screenshot':screenshot(0)})
        agent.record_feedback('unknown','SUBJECTIVE_SUCCESS_SENTINEL')
        return agent.predict('inspect desktop',{'screenshot':screenshot(1)})
    def test_native_evaluator_is_executed_and_every_request_uses_metered_glm(self):
        with tempfile.TemporaryDirectory() as root:
            script=Script();agent,meter=self.agent(root,script)
            native=upstream_evaluator();method=native.final_eval_v3_gpt4v;native_calls=[]
            def traced(obj,info,client):native_calls.append(copy.deepcopy(info));return method(obj,info,client)
            with patch.object(native,'final_eval_v3_gpt4v',traced):result=self.complete(agent)
            self.assertEqual(result[1],['DONE']);self.assertEqual(len(native_calls),1)
            self.assertEqual(len(script.external),1);self.assertEqual(len(meter.calls),len(script.calls))
            req=script.external[0];self.assertEqual(req['model'],'glm-5.3-flash')
            self.assertIn('Information seeking',req['messages'][0]['content'])
            self.assertIn('Content modification',req['messages'][0]['content'])
            self.assertNotIn('SUBJECTIVE_SUCCESS_SENTINEL',json.dumps(req))
            events=[json.loads(x) for x in (Path(root)/'agent.jsonl').read_text().splitlines()]
            self.assertEqual(sum(x['event']=='external_critic_request' for x in events),1)
            self.assertTrue(any(x.get('upstream_status')=='success' for x in events))
    def test_native_success_string_alone_never_bypasses_km_gate(self):
        with tempfile.TemporaryDirectory() as root:
            script=Script(kind='status_only');agent,meter=self.agent(root,script)
            result=self.complete(agent);self.assertNotEqual(result[1],['DONE'])
            self.assertEqual(len(script.external),2)
            self.assertNotEqual(agent.bridge.call('snapshot')['verification']['phase'],'verified')
    def test_structured_status_conflict_is_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            script=Script(kind='contradiction');agent,_=self.agent(root,script)
            self.assertNotEqual(self.complete(agent)[1],['DONE']);self.assertEqual(len(script.external),2)
    def test_real_node_validator_rejects_forged_upstream_evidence(self):
        with tempfile.TemporaryDirectory() as root:
            script=Script(kind='forged');agent,_=self.agent(root,script)
            self.assertNotEqual(self.complete(agent)[1],['DONE'])
            self.assertEqual(len(agent.bridge.call('snapshot')['transitions']),1)
    def test_uncertainty_remains_open_without_turning_into_success(self):
        with tempfile.TemporaryDirectory() as root:
            script=Script(mismatch=True);agent,_=self.agent(root,script)
            self.assertNotEqual(self.complete(agent)[1],['DONE'])
            state=agent.bridge.call('snapshot')
            self.assertNotEqual(state['verification']['phase'],'verified')
            self.assertTrue(any(e['type']=='hld_gui_verdict' and e['accepted'] is False for e in state['events']))
    def test_one_format_repair_uses_identical_images_and_all_calls_are_charged(self):
        with tempfile.TemporaryDirectory() as root:
            script=Script(kind='bad_first');agent,meter=self.agent(root,script)
            self.assertEqual(self.complete(agent)[1],['DONE']);self.assertEqual(len(script.external),2)
            self.assertEqual(script.external[0]['messages'][:2],script.external[1]['messages'][:2])
            self.assertEqual(len(meter.calls),len(script.calls));self.assertGreater(meter.spent,0)
            self.assertEqual(len(agent.bridge.call('snapshot')['transitions']),1)
    def test_transport_failure_is_not_retried_inside_native_evaluator(self):
        class Failing(Script):
            failed=0
            def __call__(self,payload):
                if 'KM adaptation of Agent-Eval-Refine' in payload['messages'][0]['content']:
                    self.failed+=1;raise RunStop('transport unavailable')
                return super().__call__(payload)
        with tempfile.TemporaryDirectory() as root:
            script=Failing();agent,meter=self.agent(root,script)
            self.assertNotEqual(self.complete(agent)[1],['DONE']);self.assertEqual(script.failed,1)
            self.assertEqual(list(meter.calls.values())[-1]['status'],'reserved')
    def test_budget_exhaustion_before_external_critic_cannot_bypass_accounting(self):
        class Exhaust(Script):
            def __call__(self,payload):
                out=super().__call__(payload)
                if self.calls[-1]['role']=='critic' and self.calls[-1]['context']['stage']=='verify':self.meter.config['budget_cny']=self.meter.spent
                return out
        with tempfile.TemporaryDirectory() as root:
            script=Exhaust();agent,meter=self.agent(root,script);script.meter=meter
            self.assertNotEqual(self.complete(agent)[1],['DONE']);self.assertEqual(len(script.external),0)
    def test_unknown_backend_and_missing_evidence_contract_fail_closed(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(ValueError):SUZAgent(config(critic_backend='typo'),root)
            with self.assertRaises(ValueError):SUZAgent(config(reliable_evidence=False),root)
    def test_upstream_fingerprints_are_exact_and_tampering_is_rejected(self):
        upstream_evaluator.cache_clear()
        original=Path.read_bytes
        def tampered(p):return b'corrupted' if p==ROOT/'evaluator.py' else original(p)
        with patch.object(Path,'read_bytes',tampered):
            with self.assertRaisesRegex(ValueError,'fingerprint'):upstream_evaluator()
        upstream_evaluator.cache_clear();self.assertTrue(callable(upstream_evaluator()))
    def test_baseline_never_instantiates_external_critic(self):
        with tempfile.TemporaryDirectory() as root:
            script=Script();agent,_=self.agent(root,script,mode='opencua_baseline')
            self.assertIsNone(agent.external_critic)

    def test_altered_images_remote_urls_and_privileged_fields_send_no_request(self):
        with tempfile.TemporaryDirectory() as root:
            script=Script();agent,meter=self.agent(root,script);self.complete(agent)
            context=agent.bridge.call('context',role='critic',stage='verdict');images=context.pop('images')
            before=len(meter.calls)
            corrupt=copy.deepcopy(images);corrupt[0]['sha256']='0'*64
            with self.assertRaisesRegex(ValueError,'altered'):agent.external_critic.evaluate(context,corrupt)
            corrupt=copy.deepcopy(images);corrupt[0]['dataUrl']='https://hidden-grader.invalid/image.png'
            with self.assertRaisesRegex(ValueError,'local PNG'):agent.external_critic.evaluate(context,corrupt)
            injected=copy.deepcopy(context);injected['payload']['completionCandidate']='I_SUCCEEDED_SENTINEL'
            with self.assertRaisesRegex(ValueError,'subjective'):agent.external_critic.evaluate(injected,images)
            injected=copy.deepcopy(context);injected['payload']['proposed_answer']={'task_type':'RETRIEVE','status':'SUCCESS','retrieved_data':[0],'opinion':'I_SUCCEEDED_SENTINEL'}
            with self.assertRaisesRegex(ValueError,'commentary'):agent.external_critic.evaluate(injected,images)
            self.assertEqual(len(meter.calls),before)

    def test_archived_frames_are_chronological_and_objective_answer_is_preserved(self):
        with tempfile.TemporaryDirectory() as root:
            script=Script();agent,meter=self.agent(root,script);self.complete(agent)
            context=agent.bridge.call('context',role='critic',stage='verdict');images=context.pop('images')
            context['payload']['proposed_answer']={'task_type':'RETRIEVE','status':'SUCCESS','retrieved_data':[0]}
            agent.external_critic.evaluate(context,list(reversed(images)))
            request=script.external[-1]
            text=json.dumps(request)
            self.assertIn('"retrieved_data": [0]',text.replace('\\"','"'))
            labels=[x['text'] for x in request['messages'][1]['content'] if x.get('type')=='text' and x['text'].startswith('Raw screenshot')]
            self.assertIn('F0',labels[0]);self.assertIn('F1',labels[-1])
            self.assertEqual(sum(x['type']=='image_url' for x in request['messages'][1]['content']),len(images))

    def test_transient_keyframe_reaches_native_critic_with_its_executed_action(self):
        with tempfile.TemporaryDirectory() as root:
            script=Script();agent,_=self.agent(root,script)
            agent.predict('inspect desktop',{'screenshot':screenshot(0)})
            raw=screenshot(2)
            result=agent.predict('inspect desktop',{'screenshot':screenshot(1),'transient_keyframes':[
                {'base64':base64.b64encode(raw).decode(),'source_sha256':hashlib.sha256(raw).hexdigest(),
                 'offset_seconds':.4,'ocr_text':'desktop saved'}]})
            self.assertEqual(result[1],['DONE'])
            contents=script.external[0]['messages'][1]['content']
            self.assertTrue(any(x.get('text','').startswith('Raw screenshot T1_0') for x in contents))
            self.assertEqual(agent.bridge.call('snapshot')['transientFrames'][0]['evidence_id'],'E1')
            self.assertTrue(any(x.get('image_url',{}).get('url','').endswith(base64.b64encode(raw).decode()) for x in contents))

    def test_native_retrieval_then_verdict_uses_old_frames_without_replaying_gui(self):
        class History(Script):
            def __call__(self,payload):
                result=super().__call__(payload)
                if self.calls[-1]['role']=='solver' and self.solver_count<=8:
                    return response('## Thought:\nInspect\n## Action:\nScroll\n```python\npyautogui.scroll(-1)\n```')
                return result
        with tempfile.TemporaryDirectory() as root:
            script=History(kind='retrieve_once');agent,meter=self.agent(root,script)
            for i in range(9):result=agent.predict('inspect desktop',{'screenshot':screenshot(i%3)})
            self.assertEqual(result[1],['DONE']);self.assertEqual(len(script.external),2)
            second=script.external[1]['messages'][1]['content']
            self.assertTrue(any(x.get('text','').startswith('Raw screenshot F1 ') for x in second))
            self.assertEqual(len(agent.bridge.call('snapshot')['transitions']),8)
            self.assertEqual(len(meter.calls),len(script.calls))

    def test_staged_release_contains_native_sources_and_preserves_authorized_runtime_policy(self):
        spec=importlib.util.spec_from_file_location('stage_external',Path('scripts/stage_critic_release.py'))
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);original=config(max_steps=2147483647,max_requests=2147483647,max_seconds=999999999,
                base_url='https://example.invalid/v1',request_timeout=777,transport='existing_stream',
                shared_budget={'total_limit_cny':800,'bucket_limit_cny':8})
            path=root/'existing.json';path.write_text(json.dumps(original));dest=root/'release'
            module.stage(dest,path);out=json.loads((dest/'model-config.json').read_text())
            for key in ['max_steps','max_requests','max_seconds','budget_cny','shared_budget','base_url','request_timeout','transport','solver_model','role_model']:
                self.assertEqual(out[key],original[key])
            self.assertEqual(out['critic_backend'],BACKEND)
            for name in BLOBS:self.assertEqual((dest/'vendor/agent_eval_refine'/name).read_bytes(),(ROOT/name).read_bytes())
            with self.assertRaises(FileExistsError):module.stage(dest,path)

if __name__=='__main__':unittest.main()
