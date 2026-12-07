import copy,io,json,queue,tempfile,unittest
from types import SimpleNamespace
from python.runtime import MeteredClient,ControllerBridge,RunStop
from python.agent_eval_critic import project_protocol_metadata
from test_runtime import configuration,response

class RepairTests(unittest.TestCase):
    def test_usage_above_request_but_below_full_reservation_is_settled_once(self):
        with tempfile.TemporaryDirectory() as root:
            cfg=configuration();cfg.update(max_input_tokens=1000,max_output_tokens=100,max_billable_output_tokens=500)
            replies=[]
            def send(p):
                replies.append(p)
                return response('valid action',usage={'prompt_tokens':100,'completion_tokens':400,
                    'completion_tokens_details':{'reasoning_tokens':350}})
            c=MeteredClient(cfg,root,sender=send)
            self.assertEqual(c.complete('solver',{'max_tokens':100}),'valid action')
            self.assertEqual(len(replies),1);self.assertEqual(replies[0]['max_tokens'],100)
            self.assertEqual(c.calls[1]['reserved_output_tokens'],500)
            self.assertAlmostEqual(c.spent,(100*cfg['input_cny_per_million']+400*cfg['output_cny_per_million'])/1e6)
    def test_full_reservation_checked_before_send_and_retained_on_unknown(self):
        with tempfile.TemporaryDirectory() as root:
            cfg=configuration();cfg.update(max_input_tokens=1000,max_output_tokens=100,max_billable_output_tokens=500,budget_cny=.003)
            c=MeteredClient(cfg,root,sender=lambda p:self.fail('must not send'))
            with self.assertRaisesRegex(RunStop,'cannot reserve'):c.complete('solver',{'max_tokens':100})
            self.assertEqual(len(c.calls),0)
        with tempfile.TemporaryDirectory() as root:
            cfg['budget_cny']=8
            def fail(p):raise RunStop('unknown transport')
            c=MeteredClient(cfg,root,sender=fail)
            with self.assertRaises(RunStop):c.complete('solver',{'max_tokens':100})
            self.assertEqual(c.calls[1]['status'],'reserved');self.assertEqual(c.calls[1]['reserved_output_tokens'],500)
    def test_exceeding_billing_bound_still_stops_with_full_actual_charge(self):
        with tempfile.TemporaryDirectory() as root:
            cfg=configuration();cfg.update(max_input_tokens=1000,max_output_tokens=100,max_billable_output_tokens=500)
            c=MeteredClient(cfg,root,sender=lambda p:response(usage={'prompt_tokens':100,'completion_tokens':501}))
            with self.assertRaisesRegex(RunStop,'token bound'):c.complete('solver',{'max_tokens':100})
            self.assertEqual(c.calls[1]['usage']['completion_tokens'],501)
            self.assertEqual(c.calls[1]['status'],'settled')
    def test_revision_binding_only_supplies_missing_request_metadata(self):
        data={'answer_revision':7};value={'decision':'accept','assessments':[{'basis':'answer','status':'met'}]}
        before=copy.deepcopy(value);out=project_protocol_metadata(value,data)
        self.assertEqual(out['assessments'][0]['answer_revision'],7);self.assertEqual(value,before)
        value['assessments'][0]['answer_revision']=3
        self.assertEqual(project_protocol_metadata(value,data)['assessments'][0]['answer_revision'],3)
    def test_retrieval_only_uses_explicit_missing_view_instruction(self):
        value={'decision':'retrieve','evaluation_status':'retrieve','task_audit':{'next_step':'Retrieve F2/F3 to inspect source'},
            'assessments':[{'status':'unknown','next_step':'Retrieve F3 and T2_0'}]}
        out=project_protocol_metadata(value,{'answer_revision':1})
        self.assertEqual(out['frame_ids'],['F2','F3','T2_0']);self.assertEqual(out['decision'],'retrieve')
        self.assertNotIn('frame_ids',project_protocol_metadata({'decision':'retrieve','task_audit':{'observed_effect':'F99 visible'}},{}))
        value['frame_ids']=['F999']
        self.assertEqual(project_protocol_metadata(value,{})['frame_ids'],['F999'])
    def test_rpc_correlates_ack_without_replay_after_timeout(self):
        bridge=object.__new__(ControllerBridge)
        bridge.process=SimpleNamespace(stdin=io.StringIO(),poll=lambda:None)
        bridge.messages=queue.Queue();bridge.rpc_timeout=.001
        bridge.messages.put(json.dumps({'ok':True,'request_id':1,'result':'ready'}))
        self.assertEqual(bridge.call('init'),'ready')
        with self.assertRaisesRegex(RunStop,'request not replayed'):bridge.call('apply')
        sent=bridge.process.stdin.getvalue()
        with self.assertRaisesRegex(RunStop,'never replay'):bridge.call('halt')
        self.assertEqual(bridge.process.stdin.getvalue(),sent)
    def test_rpc_rejects_ack_from_other_operation(self):
        bridge=object.__new__(ControllerBridge);bridge.process=SimpleNamespace(stdin=io.StringIO(),poll=lambda:None)
        bridge.messages=queue.Queue();bridge.messages.put(json.dumps({'ok':True,'request_id':99,'result':'wrong'}))
        with self.assertRaisesRegex(RunStop,'mismatched'):bridge.call('init')

if __name__=='__main__':unittest.main()
