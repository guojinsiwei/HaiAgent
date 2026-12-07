import copy,io,json,tempfile,time,types,sys,unittest,importlib.util
from pathlib import Path
from unittest.mock import Mock,patch
from python.gui_normalize import normalize_response
from python.answer_artifact import proposed_answer
from python.recovery import normalize_role_value
from python.streaming import read_completion
from test_external_critic import Script,config
from python.runtime import MeteredClient
from python.suz_agent import SUZAgent
from test_runtime import response
from test_five_roles import screenshot

class EngineeringTests(unittest.TestCase):
    def test_recorded_214_96_equivalent_envelopes_and_lists_preserve_answers(self):
        for values in [[{'title':'review','rating':2},{'title':'second','rating':1}],
                       [{'status':'Canceled','arrival_date':None}],['365.42'],['Flat Rate - Fixed']]:
            artifact=dict(task_type='RETRIEVE',status='SUCCESS',retrieved_data=values,error_details=None)
            for terminal in [artifact,values]+(values if len(values)==1 else []):
                terminal=json.dumps(terminal) if not isinstance(terminal,str) else terminal
                raw='FINAL_ANSWER_JSON: '+json.dumps(artifact)+'\n```python\ncomputer.terminate(status="success", answer='+repr(terminal)+')\n```'
                normalized=normalize_response(raw)
                self.assertEqual(proposed_answer(raw),proposed_answer(normalized))
                self.assertNotIn('answer=',normalized)
            raw='FINAL_ANSWER_JSON: '+json.dumps(artifact)+'\n```python\ncomputer.terminate(status="success", answer="wrong")\n```'
            with self.assertRaisesRegex(ValueError,'conflicts'):normalize_response(raw)

    def test_revision_binding_only_fills_missing_transport_metadata(self):
        value={'assessments':[{'basis':'answer','status':'met'},{'basis':'answer','answer_revision':0}]}
        before=copy.deepcopy(value)
        fixed=normalize_role_value('critic','verdict',value,{'payload':{'answer_revision':7}})
        self.assertEqual(fixed['assessments'][0]['answer_revision'],7)
        self.assertEqual(fixed['assessments'][1]['answer_revision'],0)
        self.assertEqual(value,before)

    def test_actual_critic_missing_redundant_status_and_revision_completes_once(self):
        class MissingMetadata(Script):
            def __call__(self,payload):
                result=super().__call__(payload)
                if self.calls[-1]['role']=='planner' and self.calls[-1]['context'].get('stage')=='contract':
                    obj=json.loads(result['choices'][0]['message']['content'])
                    obj['obligations'][-1]['evidence_type']='answer'
                    return response(json.dumps(obj))
                if self.calls[-1]['role']=='solver' and self.solver_count>=2:
                    return response('FINAL_ANSWER_JSON: {"task_type":"RETRIEVE","status":"SUCCESS","retrieved_data":["desktop"]}\n## Thought:\nObserved desktop\n## Action:\nFinish\n```python\ncomputer.terminate(status="success")\n```')
                if 'KM adaptation of Agent-Eval-Refine' in payload['messages'][0]['content']:
                    obj=json.loads(result['choices'][0]['message']['content']);obj.pop('evaluation_status')
                    obj['assessments'][-1]['basis']='answer';obj['assessments'][-1].pop('answer_revision',None)
                    return response(json.dumps(obj))
                return result
        with tempfile.TemporaryDirectory() as root:
            cfg=config();script=MissingMetadata();agent=SUZAgent(cfg,root,client=MeteredClient(cfg,root,sender=script))
            try:
                agent.predict('inspect desktop',{'screenshot':screenshot(0)})
                agent.record_feedback('success','executed')
                result=agent.predict('inspect desktop',{'screenshot':screenshot(1)})
                self.assertEqual(result[1],['DONE'],str(result)+str(agent.bridge.call('snapshot').get('roleErrors')));self.assertEqual(len(script.external),1)
            finally:agent.close()

    def test_final_done_without_blank_line_keeps_usage_and_rejects_partial(self):
        raw=b'data: {"choices":[{"delta":{"content":"safe"},"finish_reason":"stop"}],"usage":{"prompt_tokens":2,"completion_tokens":1}}\n\ndata: [DONE]'
        result=read_completion(io.BytesIO(raw),time.monotonic()+10)
        self.assertEqual(result['choices'][0]['message']['content'],'safe')
        for broken in [raw.replace(b'data: [DONE]',b''),raw.replace(b',"usage":{"prompt_tokens":2,"completion_tokens":1}',b'')]:
            with self.assertRaisesRegex(ValueError,'incomplete'):read_completion(io.BytesIO(broken),time.monotonic()+10)

    def test_ambiguous_docker_creation_survives_inspect_timeout_without_recreating(self):
        spec=importlib.util.spec_from_file_location('guard_test',Path('integrations/runtime_guard.py'))
        guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)
        from requests.exceptions import Timeout
        class NotFound(Exception):pass
        module=types.ModuleType('docker.errors');module.NotFound=NotFound;module.APIError=Exception
        container=types.SimpleNamespace(attrs={'Config':{'Labels':{'owner':'fixture'}}})
        client=Mock();client.containers.create.side_effect=Timeout();client.containers.get.side_effect=[Timeout(),NotFound(),container]
        with patch.dict(sys.modules,{'docker.errors':module}),patch.object(guard,'diagnostic'),patch.object(guard.time,'sleep'):
            self.assertIs(guard.create_named(client,'image',name='unique',labels={'owner':'fixture'}),container)
        client.containers.create.assert_called_once();self.assertEqual(client.containers.get.call_count,3)

    def test_start_reconciliation_never_restarts_exited_worker(self):
        spec=importlib.util.spec_from_file_location('guard_start',Path('integrations/runtime_guard.py'))
        guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)
        from requests.exceptions import Timeout
        container=Mock();container.id='fixture';container.status='exited';container.start.side_effect=Timeout()
        container.reload.side_effect=[Timeout(),None]
        with patch.object(guard,'diagnostic'),patch.object(guard.time,'sleep'):guard.start_known(container)
        container.start.assert_called_once()

if __name__=='__main__':unittest.main()
