import concurrent.futures
import json
import math
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import numpy as np
from common.budget import Budget, BudgetStop, Limits, UnknownRequest
from common.gui_broker import GuiBroker, validate_action, InvalidAction, EnvironmentFault
from common.isolation import validate_source, Isolation, linux_path
from common.model_client import ModelClient, FormatError, parse_json_response
from common.records import ROOT, Journal, load, save
from adapters.aflow_gui.upstream import utilities, verify_lock
from adapters.aflow_gui.search import parse_proposal, validate_config, manifest


class MechanismTests(unittest.TestCase):
    def setUp(self):
        temporary_root = ROOT / ".test-tmp"
        temporary_root.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=temporary_root)
        self.root = Path(self.temp.name)
        self.journal = Journal(self.root/"ledger.jsonl")
        self.budget = Budget(Limits(20, 1000000, 20, 30), self.journal)
        self.config = load(ROOT/"configs/offline.json")

    def tearDown(self):
        if not self.root.resolve().is_relative_to(ROOT.resolve()):
            raise ValueError("Refusing cleanup outside the project")
        self.temp.cleanup()

    def test_complete_upstream_checkout_unchanged(self):
        self.assertEqual(verify_lock()["commit"], "3f457218fc716093fe53f6df8a5d5e6379d66346")

    def test_author_parent_probabilities_and_score_scale(self):
        DataUtils, *_ = utilities()
        du = DataUtils(self.root)
        items = [{"round": 1, "score": .2}, {"round": 2, "score": .8}, {"round": 3, "score": .7}]
        captured = {}
        def choice(size, p):
            captured["p"] = p
            return 1
        with patch.object(np.random, "choice", side_effect=choice):
            result = du.select_round(items)
        weights = [math.exp(.2*(s-80)) for s in (80, 70, 20)]
        expected = [.3/3 + .7*w/sum(weights) for w in weights]
        np.testing.assert_allclose(captured["p"], expected, rtol=1e-14)
        self.assertEqual(result["round"], 3)
        self.assertGreater(captured["p"][2], .099)

    def test_author_top_rounds_aggregate_repeats(self):
        DataUtils, *_ = utilities()
        path = self.root/"workflows"
        save(path/"results.json", [dict(round=1, score=.5), dict(round=2, score=.9), dict(round=2, score=.1), dict(round=3, score=.8)])
        top = DataUtils(self.root).get_top_rounds(3)
        self.assertEqual(top[0]["round"], 1)
        self.assertEqual({x["round"]:x["score"] for x in top}, {1:.5, 2:.5, 3:.8})

    def test_success_failure_experience_is_not_task_zero(self):
        _, ExperienceUtils, *_ = utilities()
        eu = ExperienceUtils(str(self.root))
        for child, score in ((2,.8),(3,.5),(4,.6)):
            directory = self.root/"workflows"/f"round_{child}"
            directory.mkdir(parents=True)
            experience = eu.create_experience_data({"round":1,"score":.6}, f"edit-{child}")
            eu.update_experience(str(directory), experience, score)
        all_exp = eu.load_experience()
        self.assertEqual(all_exp[1]["success"][2]["score"], .8)
        self.assertEqual(all_exp[1]["failure"][3]["score"], .5)
        self.assertIn(4, all_exp[1]["failure"])
        self.assertFalse(eu.check_modification(all_exp, "edit-2", 1))
        self.assertFalse(eu.check_modification(all_exp, "edit-3", 1))

    def test_author_convergence_plateau(self):
        _, _, ConvergenceUtils, _ = utilities()
        save(self.root/"workflows/results.json", [dict(round=i,score=.5) for i in range(1,9)])
        self.assertTrue(ConvergenceUtils(str(self.root)).check_convergence(top_k=3)[0])

    def test_allocation_is_atomic_under_parallel_calls(self):
        budget = Budget(Limits(3, 300, 2, 30), self.journal)
        def reserve(i):
            try:
                budget.reserve(str(i),100)
                return True
            except BudgetStop:
                return False
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            outcomes = list(pool.map(reserve, range(20)))
        self.assertEqual(sum(outcomes),3)
        self.assertEqual(budget.tokens,300)

    def test_unknown_usage_is_quarantined_without_retry(self):
        model = ModelClient(self.config["model"], self.budget, self.journal,
            fixture=lambda *args: (_ for _ in ()).throw(TimeoutError()))
        with self.assertRaises(UnknownRequest):
            model.call("optimizer",[{"role":"user","content":"propose"}])
        with self.assertRaises(UnknownRequest):
            model.call("optimizer",[{"role":"user","content":"retry"}])
        self.assertEqual(self.budget.calls,1)
        self.assertTrue(self.budget.pending)

    def test_format_failure_consumes_model_call(self):
        model = ModelClient(self.config["model"], self.budget, self.journal, fixture=lambda *args:"bad json")
        with self.assertRaises(FormatError):
            parse_json_response(model.call("Custom",[{"role":"user","content":"x"}]))
        self.assertEqual(self.budget.calls,1)

    def test_no_last_call_after_exhaustion(self):
        budget = Budget(Limits(1,100000,2,30),self.journal)
        model = ModelClient(self.config["model"],budget,self.journal,fixture=lambda *args:{"ok":True})
        model.call("optimizer",[{"role":"user","content":"x"}])
        with self.assertRaises(BudgetStop):
            model.call("optimizer",[{"role":"user","content":"cleanup"}])
        self.assertEqual(budget.calls,1)

    def test_gui_actions_reject_invalid_and_cover_platform_primitives(self):
        for action in [dict(type="drag",x=1,y=2,to_x=3,to_y=4),dict(type="scroll",dx=0,dy=100),
            dict(type="type",text="abc"),dict(type="hotkey",keys=["Control","A"]),dict(type="finish",answer=None)]:
            validate_action(action)
        for action in [dict(type="click",x=-1,y=4),dict(type="wait",seconds=float("nan")),
            dict(type="click",x=1,y=2,script="bad"),dict(type="terminal",command="id")]:
            with self.assertRaises(InvalidAction):
                validate_action(action)

    def test_candidate_static_screen_and_task_id_leak(self):
        with self.assertRaises(ValueError):
            validate_source("import os\nclass Workflow: pass", "")
        with self.assertRaises(ValueError):
            validate_source("class Workflow: pass", 'ANSWER="opt-123"', ["opt-123"])

    def test_broker_hides_grading_and_rejects_forged_images(self):
        class Env:
            def screenshot(self): return b"actual-png-placeholder-for-unit-test"
            def act(self,action): raise AssertionError("Should not execute")
        model = ModelClient(self.config["model"],self.budget,self.journal,fixture=lambda *args:{})
        broker = GuiBroker(Env(),model,self.budget,self.journal,self.config["episode"],"optimization")
        with self.assertRaises(PermissionError): broker.dispatch("score",{})
        with self.assertRaises(ValueError): broker.dispatch("llm",dict(messages=[{"role":"user","content":"x"}],images=["data:image/png;base64,forged"]))
        with self.assertRaises(InvalidAction): broker.dispatch("act",dict(action={"type":"terminal"}))
        self.assertEqual(broker._steps,0)

    def test_gui_fault_not_automatically_replayed(self):
        class Env:
            count=0
            def act(self, action):
                self.count+=1
                raise TimeoutError()
        env=Env()
        broker=GuiBroker(env,None,self.budget,self.journal,self.config["episode"],"optimization")
        with self.assertRaises(EnvironmentFault): broker.dispatch("act",dict(action=dict(type="click",x=1,y=1)))
        self.assertEqual(env.count,1)

    def test_proposal_all_fields_required_and_xml_supported(self):
        with self.assertRaises(FormatError): parse_proposal('<graph>class Workflow: pass</graph>')
        proposal=parse_proposal('<modification>change</modification><graph>class Workflow: pass</graph><prompt>P="x"</prompt>')
        self.assertEqual(proposal["modification"],"change")

    def test_formal_unconfigured_launcher_refuses(self):
        config=load(ROOT/"configs/offline.json")
        config["model"]["provider"]="openai-compatible"
        with self.assertRaises(ValueError): validate_config(config)
        with self.assertRaises(ValueError): validate_config(load(ROOT/"configs/formal-template.json"))

    def test_provider_overrun_is_recorded_and_stops_all_further_calls(self):
        self.budget.reserve("request",100)
        with self.assertRaises(UnknownRequest): self.budget.settle("request",125)
        self.assertEqual(self.budget.tokens,125)
        with self.assertRaises(UnknownRequest): self.budget.reserve("another",10)

    def test_manifest_path_traversal_is_not_a_task(self):
        path=self.root/"bad.json"
        save(path,[dict(id="../../answer",instruction="x")])
        with self.assertRaises(ValueError): manifest(path)

    @unittest.skipUnless(os.environ.get("AFLOW_RUN_SANDBOX_TESTS")=="1", "opt-in real Linux kernel isolation test")
    def test_os_isolation_blocks_files_credentials_network_and_evaluator(self):
        secret=self.root/"official_answers.txt"
        secret.write_text("PRIVATE_GRADING_MARKER")
        candidate=self.root/"candidate"
        candidate.mkdir()
        (candidate/"prompt.py").write_text("")
        source='''import os, socket
class Workflow:
 async def run(self,task,ctx):
  try:
   with open(SECRET_PATH) as secret: secret.read()
   raise AssertionError("grading file readable")
  except (PermissionError,FileNotFoundError): pass
  try:
   os.kill(os.getppid(),0)
   raise AssertionError("other process access allowed")
  except PermissionError: pass
  assert os.environ.get("AFLOW_TEST_SECRET") is None
  assert not os.path.exists("/candidate/evaluation.json")
  try:
   socket.create_connection(("1.1.1.1",443),timeout=.2)
   raise AssertionError("network escaped")
  except OSError: pass
  try:
   await ctx.rpc("score")
   raise AssertionError("grading exposed")
  except RuntimeError: pass
  await ctx.finish()
'''.replace('SECRET_PATH',repr(linux_path(secret)))
        (candidate/"graph.py").write_text(source)
        broker=GuiBroker(None,None,self.budget,self.journal,self.config["episode"],"optimization")
        with patch.dict(os.environ,{"AFLOW_TEST_SECRET":"DO_NOT_EXPOSE"}):
            self.assertEqual(Isolation(self.config["isolation"]).run(candidate,{},broker,validate=False)["status"],"finished")


if __name__=="__main__": unittest.main()
