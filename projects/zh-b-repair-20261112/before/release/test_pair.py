import copy,json,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parent
for p in (ROOT/'source',ROOT/'source/yz_source',ROOT/'source/yz_source/tests'):sys.path.insert(0,str(p))
from additive.graph import solver_seed_graph,initial_graph,validate_graph,runtime_version
from additive.evolution import Registry,LearningFunction
from full_adapter import native_config
from python.suz_agent import SUZAgent
from python.runtime import MeteredClient
from test_runtime import configuration,response
from test_five_roles import screenshot
from test_planner_evidence import PlannerScript
from python.goal_policy import CONTRACT_REVIEW

class GoalScript(PlannerScript):
    def __call__(self,payload):
        if payload['messages'][0]['content']==CONTRACT_REVIEW:
            ctx=json.loads(payload['messages'][1]['content'][0]['text'])
            self.calls.append({'role':'critic','context':ctx,'payload':copy.deepcopy(payload)})
            return response(json.dumps({'decision':'accept','reason':'Task requirements preserved','obligations':ctx['untrusted_candidate']['obligations']}))
        return super().__call__(payload)

class PairTests(unittest.TestCase):
    def config(self,graph):
        cfg=json.loads((ROOT/'source/osworld_verified.json').read_text())
        cfg.update(graph=graph,design='fullgraph_paired_v1',allow_live=False,task_manifest=[])
        return cfg
    def agent(self,d,graph,sender,web=False):
        config=self.config(graph);v={'version_id':'test','graph':graph,'task_experiences':[]}
        cfg=native_config(config,v,configuration(),'test','webarena_verified' if web else 'osworld_verified')
        cfg['monitor_every']=1
        meter=MeteredClient(cfg,d,sender=sender);a=SUZAgent(cfg,d,client=meter)
        self.addCleanup(a.close);return a,meter
    def test_a_has_only_solver_model_calls_and_native_done(self):
        calls=[]
        def sender(p):calls.append(p);return response('## Thought:\nVisible desktop inspected\n## Action:\nFinish\n```python\ncomputer.terminate(status="success")\n```')
        with tempfile.TemporaryDirectory() as d:
            a,m=self.agent(d,solver_seed_graph(),sender)
            out=a.predict('inspect desktop',{'screenshot':screenshot()})
            self.assertEqual(out[1],['DONE']);self.assertEqual(len(calls),1)
            state=a.bridge.call('snapshot');self.assertFalse(state['contractReady'])
            self.assertEqual(state['halted'],'solver_declared_done')
            self.assertTrue(all(c['role']=='solver' for c in m.calls.values()))
    def test_fail_is_repaired_on_same_frame_then_real_gui_proposal(self):
        count=[0]
        def sender(p):
            count[0]+=1
            code='computer.terminate(status="fail")' if count[0]==1 else 'pyautogui.click(28,14)'
            return response('## Thought:\nInspect current state\n## Action:\nAct\n```python\n'+code+'\n```')
        with tempfile.TemporaryDirectory() as d:
            a,m=self.agent(d,solver_seed_graph(),sender);out=a.predict('inspect desktop',{'screenshot':screenshot()})
            self.assertNotEqual(out[1],['FAIL']);self.assertEqual(len(m.calls),2)
            state=a.bridge.call('snapshot');self.assertEqual(len(state['frames']),1)
            self.assertFalse(any(e['type']=='failure_requested' and e.get('allowed') for e in state['events']))
    def test_b_full_original_roles_complete_with_native_critic(self):
        with tempfile.TemporaryDirectory() as d:
            script=GoalScript();a,m=self.agent(d,initial_graph(),script)
            out=a.predict('inspect desktop',{'screenshot':screenshot()});self.assertNotEqual(out[1],['FAIL'])
            a.record_feedback('unknown','synthetic executed action receipt')
            out=a.predict('inspect desktop',{'screenshot':screenshot(1)})
            self.assertEqual(out[1],['DONE'])
            self.assertEqual(a.bridge.call('snapshot')['halted'],'visually_accepted')
            self.assertEqual(set(x['role'] for x in m.calls.values()),{'solver','converter','planner','monitor','critic'})
    def test_web_plain_done_rejected_then_valid_answer_reaches_public_extractor(self):
        count=[0]
        answer={'task_type':'RETRIEVE','status':'SUCCESS','retrieved_data':['visible item'],'error_details':None}
        def sender(p):
            count[0]+=1
            text='plain text' if count[0]==1 else 'FINAL_ANSWER_JSON: '+json.dumps(answer)
            return response('## Thought:\n'+text+'\n## Action:\nFinish\n```python\ncomputer.terminate(status="success")\n```')
        with tempfile.TemporaryDirectory() as d:
            a,m=self.agent(d,solver_seed_graph(),sender,True);out=a.predict('inspect desktop',{'screenshot':screenshot()})
            self.assertEqual(out[1],['DONE'],str(out)+'\n'+(Path(d)/'agent.jsonl').read_text()[-9000:]);self.assertEqual(count[0],2)
            from python.answer_artifact import proposed_answer
            self.assertEqual(proposed_answer(out[0]),{k:answer[k] for k in ('task_type','status','retrieved_data')})
    def test_both_have_identical_executor_settings_except_graph(self):
        configs=[]
        for g in (solver_seed_graph(),initial_graph()):
            c=native_config(self.config(g),{'version_id':'v','graph':g,'task_experiences':[]},configuration(),'test','osworld_verified')
            del c['collaboration_evolution'];configs.append(c)
        self.assertEqual(*configs)
    def test_fragment_host_passes_live_publication_type_guard(self):
        from additive.fragments import FragmentEvaluator
        from additive.experiment import EpisodeEvaluator
        self.assertTrue(issubclass(FragmentEvaluator,EpisodeEvaluator))

    def test_failure_terminal_rejected_in_every_candidate(self):
        g=solver_seed_graph();next(n for n in g['nodes'] if n['type']=='finalize')['mode']='failure'
        with self.assertRaises(ValueError):validate_graph(g)
    def test_a_can_learn_and_publish_full_b_graph_under_existing_fragment_policy(self):
        cfg=self.config(solver_seed_graph())
        with tempfile.TemporaryDirectory() as d:
            registry=Registry(d,cfg)
            class Model:
                live=False;model='glm-5.3-flash';reasoning_effort='low'
                def complete(self,role,messages):
                    assert role=='learn_workflow'
                    return {'decision':'propose','graph':initial_graph(),'collaboration_experiences':[{'condition':'Repeated unverified completion','lesson':'Use independent completion review','avoid_when':'','sources':[{'task_id':'t','steps':[0]}]}]}
            learner=LearningFunction(cfg,registry,Model())
            result=learner.learn([{'task_id':'t','split':'train','completed':True,'transitions':[{'step':0}]}])
            self.assertIn('candidate_id',result['lanes']['workflow'],result)
            cid=result['lanes']['workflow']['candidate_id']
            class Evaluate:
                live=False;fragment=True
                def select(self,*args):return [{'task_id':'fragment','split':'fragment'}]
                def __call__(self,spec,version):return dict(task_id='fragment',version_id=version['version_id'],completed=True,score=1,cost=0,engineering_error=False,input_sha256='same')
            report=learner.evaluate(cid,Evaluate())
            self.assertEqual(report['status'],'published');self.assertEqual(registry.current()['graph'],initial_graph())
            self.assertFalse(registry.current()['task_experiences'])
            self.assertFalse(report['quality_gain_proven'])

if __name__=='__main__':unittest.main()
