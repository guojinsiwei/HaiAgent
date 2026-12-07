import sys,json,tempfile,unittest,copy
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT/'source'),str(ROOT/'source/yz_source'),str(ROOT/'source/yz_source/tests')]
from additive.graph_admission import check_graph_admission
from additive.graph import initial_graph,solver_seed_graph
from additive.fragments import FragmentEvaluator
from additive.evolution import LearningFunction
from python.main_workflow_execution import _finalize
from types import SimpleNamespace

class Factory:
 live=False

class RepairTests(unittest.TestCase):
 def test_unknown_fragment_request_is_preserved_before_any_new_admission(self):
  candidate={'parent_version_id':'p','fragment_progress':{'inflight':{'side':'candidate'},'pairs':[]},'version':{'graph':{}}}
  before=copy.deepcopy(candidate)
  learner=LearningFunction.__new__(LearningFunction)
  result=learner._evaluate_fragment(candidate,{'versions':{'p':{}}},None)
  self.assertEqual(result['reason'],'unknown_dispatch_not_replayed')
  self.assertEqual(candidate,before)
 def test_missing_completion_response_never_invents_a_submission(self):
  recover=[]
  agent=SimpleNamespace(completion_proposal=None,_recover=lambda *args:recover.append(args))
  self.assertIsNone(_finalize(agent,'success',None));self.assertEqual(len(recover),1)
 def test_invalid_web_answer_cannot_reach_native_submission_gate(self):
  recover=[]
  agent=SimpleNamespace(completion_proposal=('claim without an answer',{}),config={'require_final_answer':True},_recover=lambda *args:recover.append(args))
  self.assertIsNone(_finalize(agent,'success',None));self.assertEqual(len(recover),1)
 def test_full_native_seed_and_single_solver_have_feasible_completion(self):
  for g in [initial_graph(),solver_seed_graph()]:self.assertEqual(check_graph_admission(g)['status'],'passed')
 def test_critic_without_contract_is_rejected(self):
  g=solver_seed_graph();next(n for n in g['nodes'] if n['id']=='capture')['on_success']='verify'
  g['nodes'].append(dict(id='verify',type='role',role='critic',stage='verify',on_success='finish',on_failure='recover'))
  with self.assertRaisesRegex(ValueError,'completion|contract'):check_graph_admission(g)
 def test_verification_ready_cannot_bootstrap_its_own_verifier(self):
  g=solver_seed_graph();next(n for n in g['nodes'] if n['id']=='capture')['on_success']='gate'
  g['nodes'] += [dict(id='gate',type='branch',condition={'kind':'verification_ready'},on_true='verify',on_false='solver'),dict(id='verify',type='role',role='critic',stage='verify',on_success='finish',on_failure='recover')]
  with self.assertRaisesRegex(ValueError,'completion'):check_graph_admission(g)
 def test_monitor_cannot_depend_on_its_own_unproduced_verdict(self):
  g=solver_seed_graph();next(n for n in g['nodes'] if n['id']=='capture')['on_success']='gate'
  g['nodes'] += [dict(id='gate',type='branch',condition={'kind':'monitor_stalled'},on_true='monitor',on_false='finish'),dict(id='monitor',type='role',role='monitor',stage=None,on_success='solver',on_failure='recover')]
  with self.assertRaisesRegex(ValueError,'Monitor'):check_graph_admission(g)
 def test_original_and_nested_resume_directories_bind_same_real_lane(self):
  with tempfile.TemporaryDirectory() as td:
   lane=Path(td)/'B/osworld_verified';arm=lane/'arms/without_memory';reg=arm/'train/registry';reg.mkdir(parents=True)
   (reg/'registry.json').write_text('{}');(lane/'tasks.json').write_text('[]');(lane/'cases/evolution').mkdir(parents=True)
   for d in [arm/'fragment-evaluation',arm/'fragment-evaluation-v2-continuations/123-456']:
    f=FragmentEvaluator({},[],d,Factory(),None)
    self.assertEqual(f.armroot,arm);self.assertEqual(f.lane_root,lane)
    self.assertEqual(f.select({'new_experiences':[]},{}),[])
 def test_missing_registry_and_missing_case_directory_fail_loudly(self):
  with tempfile.TemporaryDirectory() as td:
   with self.assertRaisesRegex(ValueError,'registry'):FragmentEvaluator({},[],Path(td)/'eval',Factory(),None)
   lane=Path(td)/'B/web';arm=lane/'arms/without_memory';reg=arm/'train/registry';reg.mkdir(parents=True);(reg/'registry.json').write_text('{}')
   with self.assertRaisesRegex(ValueError,'manifest|cases'):FragmentEvaluator({},[],arm/'eval',Factory(),None)
if __name__=='__main__':unittest.main()
