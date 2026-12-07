import copy,tempfile,unittest,time
from pathlib import Path
from test_evaluation_runner import BASE,TEMP
from python.runtime import MeteredClient,RunStop
from python.collaboration_learning import validate_learning_config,build_learning_input,_eligible_indices,_coordination_event

def response(_):return {'choices':[{'finish_reason':'stop','message':{'content':'{}'}}],'usage':{'prompt_tokens':10,'completion_tokens':10}}

class LearningPhaseTests(unittest.TestCase):
    def test_clipped_trace_keeps_original_accepted_and_coordination_anchors(self):
        events=[{'type':'role_applied','role':'monitor','step':1,'answer':{'outcome':'effective'}},
                {'type':'main_workflow_operation_completed','step':1,'role':'monitor','outcome':'success'}]
        events += [{'type':'diagnostic','step':n+2,'text':'x'*900} for n in range(40)]
        snapshot={'taskId':'task','instruction':'inspect','step':42,'current':'F42','halted':'limit','events':events,'evidence':{}}
        data=build_learning_input(snapshot,'a'*64,[],6000)
        self.assertFalse(data['coverage']['complete'])
        self.assertIn(0,_eligible_indices(snapshot,data))
        rows={r['index']:r['value'] for r in data['events']}
        self.assertEqual(rows[0],events[0]);self.assertEqual(rows[1],events[1])
        self.assertTrue(_coordination_event(rows[1]))
    def test_explicit_learning_clock_is_accepted_and_bounded(self):
        cfg=copy.deepcopy(BASE)
        cfg['collaboration_learning']={'enabled':True,'registry_dir':str(TEMP.resolve()),'max_seconds':900}
        self.assertEqual(validate_learning_config(cfg)['max_seconds'],900)
        cfg['collaboration_learning']['max_seconds']=1801
        with self.assertRaises(ValueError):validate_learning_config(cfg)

    def test_full_workflow_output_limit_stays_within_native_cap(self):
        cfg=copy.deepcopy(BASE);cfg['max_output_tokens']=32768
        cfg['collaboration_learning']={'enabled':True,'registry_dir':str(TEMP.resolve()),'max_output_tokens':32768}
        self.assertEqual(validate_learning_config(cfg)['max_output_tokens'],32768)
        cfg['collaboration_learning']['max_output_tokens']=32769
        with self.assertRaises(ValueError):validate_learning_config(cfg)
    def meter(self,**changes):
        folder=tempfile.TemporaryDirectory(dir=TEMP);self.addCleanup(folder.cleanup)
        cfg=copy.deepcopy(BASE);cfg.update(changes)
        return MeteredClient(cfg,folder.name,sender=response)

    def test_expired_solve_clock_has_one_bounded_learning_window(self):
        client=self.meter();client.start-=client.max_seconds+1
        with self.assertRaises(RunStop):client.complete('solver',{'max_tokens':100})
        with client.learning_phase(30):
            client.complete('collaboration_learning',{'max_tokens':100})
            with self.assertRaises(RunStop):client.complete('solver',{'max_tokens':100})
        self.assertEqual(len(client.calls),1)
        with self.assertRaises(RunStop):client.complete('solver',{'max_tokens':100})
        with self.assertRaises(ValueError):
            with client.learning_phase(30):pass

    def test_phase_retains_request_count_and_spend(self):
        client=self.meter(max_requests=1)
        client.complete('solver',{'max_tokens':100});spent=client.spent
        with client.learning_phase(30):
            with self.assertRaises(RunStop):client.complete('collaboration_learning',{'max_tokens':100})
        self.assertEqual(len(client.calls),1);self.assertEqual(client.spent,spent)

    def test_unknown_reservation_is_not_released_by_learning_window(self):
        client=self.meter(max_requests=1)
        def fail(_):raise RunStop('unknown transport')
        client.sender=fail
        with self.assertRaises(RunStop):client.complete('solver',{'max_tokens':100})
        spent=client.spent
        with client.learning_phase(30):
            with self.assertRaises(RunStop):client.complete('collaboration_learning',{'max_tokens':100})
        self.assertEqual(client.spent,spent);self.assertEqual(client.calls[1]['status'],'reserved')

    def test_window_expires_and_exception_restores_solve_deadline(self):
        client=self.meter()
        with self.assertRaisesRegex(ValueError,'intentional'):
            with client.learning_phase(30):
                client._phase_deadline=time.monotonic()-1
                with self.assertRaises(RunStop):client.complete('collaboration_learning',{'max_tokens':100})
                raise ValueError('intentional')
        self.assertFalse(hasattr(client,'_phase_deadline'));self.assertEqual(len(client.calls),0)
