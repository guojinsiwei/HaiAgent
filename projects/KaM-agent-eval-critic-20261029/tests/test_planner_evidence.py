import copy,hashlib,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from python.suz_agent import SUZAgent
from python.runtime import MeteredClient
from python.gui_sync import ObservationGate
from test_runtime import configuration,response
from test_hld_critic import HldScript
from test_five_roles import screenshot

class PlannerScript(HldScript):
    def __call__(self,payload):
        if 'stage=contract.' in payload['messages'][0]['content']:
            ctx=json.loads(payload['messages'][1]['content'][0]['text'])
            self.calls.append(dict(role='planner',context=copy.deepcopy(ctx),payload=copy.deepcopy(payload)))
            return response(json.dumps({'obligations':[dict(id='G1',quote='desktop',predicate='desktop inspected',
                evidence_requirement='visible desktop',temporal_scope='final_state')]}))
        return super().__call__(payload)

class EvidenceTests(unittest.TestCase):
    def test_real_bridge_planner_contract_and_critic_verdict_no_extra_contract_model(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg=configuration();cfg.update(hld_critic=True,planner_contract=True,adaptive_recovery=True,
                active_verification=True,route_feedback=True,monitor_every=99,route_window=99)
            script=PlannerScript();meter=MeteredClient(cfg,folder,sender=script)
            a=SUZAgent(cfg,folder,client=meter)
            try:
                with patch('urllib.request.urlopen',side_effect=AssertionError('no paid calls')):
                    a.predict('inspect desktop',{'screenshot':screenshot(0)})
                    a.record_feedback('unknown','SUBJECTIVE_SUCCESS_SENTINEL')
                    result=a.predict('inspect desktop',{'screenshot':screenshot(1)})
                self.assertEqual(result[1],['DONE'])
                self.assertEqual([c['context']['stage'] for c in script.calls if c['role']=='critic'],['verify','verdict'])
                self.assertEqual(a.bridge.call('snapshot')['contractVersion']['author'],'planner')
                self.assertTrue(all('SUBJECTIVE_SUCCESS_SENTINEL' not in json.dumps(c) for c in script.calls if c['role']=='critic'))
                self.assertEqual(len(meter.calls),len(script.calls))
            finally:a.close()

    def test_temporary_toast_is_saved_even_after_disappearing_and_indexed(self):
        clock=[0.];base=screenshot(0);toast=screenshot(1)
        class Env:
            def get_screenshot(self):return toast if .4<=clock[0]<1.0 else base
        class OCR:
            def inspect(self,raw):return dict(status='ok',source_sha256=hashlib.sha256(raw).hexdigest(),
                loading_hint=False,text='Sent successfully' if raw==toast else 'Inbox',interruptions=[])
        with tempfile.TemporaryDirectory() as folder:
            gate=ObservationGate({'mode':'suz','gui_sync':{'enabled':True,'keyframes':True}},folder,
                clock=lambda:clock[0],sleep=lambda t:clock.__setitem__(0,clock[0]+t),ocr=OCR())
            result=gate.observe(Env(),{'screenshot':base},previous=base)
            self.assertEqual(result['screenshot'],base)
            self.assertTrue(any(f['ocr_text']=='Sent successfully' for f in result['transient_keyframes']))
            self.assertTrue((Path(folder)/'sampled-frames'/(hashlib.sha256(toast).hexdigest()+'.png')).exists())
            index=[json.loads(l) for l in (Path(folder)/'sampled-frames/index.jsonl').read_text().splitlines()]
            self.assertEqual(len(index),2)
            self.assertLess(next(f['offset_seconds'] for f in index if f['source_sha256']==hashlib.sha256(toast).hexdigest()),1)
