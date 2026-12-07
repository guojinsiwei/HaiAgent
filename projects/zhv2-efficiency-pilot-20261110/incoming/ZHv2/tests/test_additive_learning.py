"""Offline mechanism/boundary tests; no model transport or GUI is imported."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from additive.evolution import LearningFunction, LearningStopped, Registry
from additive.graph import initial_graph, iter_roles
from additive.memory import TaskMemory, retrieve_records


def configuration(task=True, workflow=True):
    return {"arm": "full", "features": {"exploration": True, "local_memory": True,
                                         "task_memory": task, "workflow_evolution": workflow},
            "graph": initial_graph(), "model": "offline-fixture", "allow_live": False,
            "validation_tasks": [{"task_id": "dev", "split": "development"},
                                 {"task_id": "val", "split": "validation"}],
            "heldout_task_ids": ["final"]}


def trajectory(task_id="train"):
    return {"task_id": task_id, "split": "train", "instruction": "save the form",
            "completed": True, "transitions": [
                {"step": 0, "action": "click save", "feedback": "required field missing", "observation_sha256": "frame-0"},
                {"step": 1, "action": "type value", "feedback": "field populated", "observation_sha256": "frame-1"}],
            "events": [{"role": "monitor", "node": "monitor", "output": {"stalled": False}}]}


def record(task_id="train", lesson="check required fields before saving"):
    return {"condition": "saving form", "lesson": lesson, "avoid_when": "readonly form",
            "sources": [{"task_id": task_id, "steps": [0, 1]}]}


def task_proposal(task_id="train"):
    return {"decision": "propose", "task_experiences": [record(task_id)]}


def workflow_proposal(task_id="train"):
    graph = initial_graph()
    graph["nodes"][1]["when"] = "stalled"
    return {"decision": "propose", "collaboration_experiences": [record(task_id, "call monitor when stalled")],
            "graph": graph}


class Client:
    live = False

    def __init__(self, task=None, workflow=None):
        self.replies = {"learn_task": task if task is not None else task_proposal(),
                        "learn_workflow": workflow if workflow is not None else workflow_proposal()}
        self.calls = []

    def complete(self, role, messages):
        self.calls.append((role, deepcopy(messages)))
        response = self.replies[role]
        if isinstance(response, Exception):
            raise response
        return deepcopy(response)


class Evaluator:
    live = False

    def __init__(self, score=None):
        self.calls = []
        self.score = score or (lambda task, version: (1 if version["task_experiences"] else 0, 1))

    def __call__(self, task, version):
        self.calls.append((deepcopy(task), deepcopy(version)))
        score, cost = self.score(task, version)
        return {"task_id": task["task_id"], "version_id": version["version_id"],
                "completed": True, "engineering_error": False, "score": score, "cost": cost}


class TaskMemoryTests(unittest.TestCase):
    def test_memory_is_grounded_ephemeral_and_bounded(self):
        memory = TaskMemory(max_items=1)
        memory.add({"condition": "save form", "lesson": "fill required fields", "avoid_when": "read only",
                    "source_steps": [0]}, accepted_steps={0})
        with self.assertRaisesRegex(ValueError, "accepted transitions"):
            memory.add({"condition": "submit", "lesson": "skip validation", "avoid_when": "",
                        "source_steps": [4]}, accepted_steps={0})
        self.assertEqual(memory.retrieve("save form")[0]["source_steps"], [0])
        self.assertEqual(TaskMemory().records, [])
        memory.add({"condition": "search", "lesson": "select exact result", "avoid_when": "",
                    "source_steps": [1]}, accepted_steps={0, 1})
        self.assertEqual(len(memory.records), 1)
        self.assertEqual(memory.records[0]["condition"], "search")

    def test_batch_validation_is_atomic_and_does_not_accept_boolean_ids(self):
        memory = TaskMemory()
        records = [{"condition": "save", "lesson": "fill", "avoid_when": "", "source_steps": [0]},
                   {"condition": "search", "lesson": "retry", "avoid_when": "", "source_steps": [True]}]
        with self.assertRaises(ValueError):
            memory.add(records, accepted_steps={0, 1})
        self.assertEqual(memory.records, [])

    def test_retrieval_returns_copies_and_preserves_applicability(self):
        item = record()
        found = retrieve_records([item], "saving readonly form")
        self.assertEqual(found[0]["avoid_when"], "readonly form")
        found[0]["sources"].clear()
        self.assertTrue(item["sources"])
        self.assertEqual(retrieve_records([item], "unrelated navigation"), [])


class LearningTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(self.temporary.cleanup)

    def setup_learning(self, config=None, client=None, suffix="registry"):
        config = config or configuration()
        registry = Registry(Path(self.temporary.name) / suffix, config)
        return registry, LearningFunction(config, registry, client or Client())

    def test_disabled_arms_do_not_invoke_learning(self):
        client = Client()
        registry, learner = self.setup_learning(configuration(False, False), client)
        self.assertEqual(learner.learn([trajectory()])["status"], "disabled")
        self.assertEqual(client.calls, [])
        self.assertEqual(registry.candidates(), [])

    def test_equal_graph_stays_inactive_and_evaluator_config_is_bound(self):
        proposal = workflow_proposal()
        proposal['graph'] = initial_graph()
        proposal['graph']['nodes'].reverse()
        registry, learner = self.setup_learning(client=Client(workflow=proposal))
        result = learner.learn([trajectory()])
        self.assertEqual(result['lanes']['workflow']['status'], 'no_runtime_change')
        evaluator = Evaluator()
        evaluator.config = {**registry.config, 'model': 'another-model'}
        with self.assertRaisesRegex(ValueError, 'evaluator configuration'):
            learner.evaluate(result['lanes']['task']['candidate_id'], evaluator)
        self.assertFalse(evaluator.calls)
        with self.assertRaisesRegex(ValueError, 'different arm/configuration'):
            Registry(registry.directory, {**registry.config, 'allow_live': True})

    def test_proposals_are_inactive_source_bound_and_lanes_are_independent(self):
        client = Client()
        registry, learner = self.setup_learning(client=client)
        before = registry.current()
        result = learner.learn([trajectory()])
        self.assertEqual(set(result["lanes"]), {"task", "workflow"})
        self.assertEqual(registry.current(), before)
        self.assertEqual(len(registry.candidates()), 2)
        self.assertEqual({item["parent_version_id"] for item in registry.candidates()}, {before["version_id"]})
        workflow_input = json.loads(client.calls[1][1][1]["content"])
        self.assertEqual(workflow_input["published_experiences"], [])
        self.assertEqual(workflow_input["unvalidated_hypotheses"], [])
        self.assertEqual(workflow_input["training_trajectories"]["train"]["transitions"][0]["step"], 0)

    def test_cross_task_history_and_unpublished_collaboration_remain_available(self):
        client = Client()
        registry, learner = self.setup_learning(client=client)
        learner.learn([trajectory()])
        learner.learn([trajectory("train2")])
        payload = json.loads(client.calls[-1][1][1]["content"])
        self.assertEqual(set(payload["training_trajectories"]), {"train2"})
        self.assertEqual({item["task_id"] for item in payload["history_index"]}, {"train", "train2"})
        self.assertEqual(len(payload["unvalidated_hypotheses"]), 1)
        self.assertEqual(registry.current()["collaboration_experiences"], [])

    def test_source_fabrication_rejects_only_that_lane(self):
        invalid = task_proposal()
        invalid["task_experiences"][0]["sources"][0]["steps"] = [99]
        registry, learner = self.setup_learning(client=Client(task=invalid))
        result = learner.learn([trajectory()])
        self.assertEqual(result["lanes"]["task"]["status"], "repair_pending")
        self.assertEqual(result["lanes"]["workflow"]["status"], "proposed")
        self.assertTrue(any(event["event"] == "proposal_repair_queued" for event in registry.history()))

    def test_task_lane_cannot_edit_graph_and_fixed_arm_never_calls_workflow(self):
        invalid = task_proposal()
        invalid["graph"] = workflow_proposal()["graph"]
        client = Client(task=invalid)
        registry, learner = self.setup_learning(configuration(True, False), client)
        result = learner.learn([trajectory()])
        self.assertEqual(result["lanes"]["task"]["status"], "repair_pending")
        self.assertEqual([call[0] for call in client.calls], ["learn_task"] * 5)
        self.assertEqual(registry.current()["graph"], initial_graph())

    def test_training_rejects_validation_heldout_and_incomplete_episodes(self):
        registry, learner = self.setup_learning()
        for task_id, split, completed in [("dev", "train", True), ("final", "train", True),
                                          ("x", "heldout", True), ("x", "train", False)]:
            source = trajectory(task_id)
            source.update(split=split, completed=completed)
            with self.assertRaises(ValueError):
                learner.learn([source])
        self.assertEqual(registry.candidates(), [])

    def test_training_identity_is_immutable(self):
        _, learner = self.setup_learning()
        learner.learn([trajectory()])
        changed = trajectory()
        changed["transitions"][0]["feedback"] = "different outcome"
        with self.assertRaisesRegex(ValueError, "immutable evidence"):
            learner.learn([changed])

    def test_publication_executes_paired_tasks_and_survives_restart(self):
        config = configuration(True, False)
        registry, learner = self.setup_learning(config)
        proposal = learner.learn([trajectory()])["lanes"]["task"]
        evaluator = Evaluator()
        report = learner.evaluate(proposal["candidate_id"], evaluator)
        self.assertEqual(report["status"], "published")
        self.assertEqual(report["mode"], "offline")
        self.assertEqual(len(evaluator.calls), 2)
        self.assertEqual(registry.current()["training_task_ids"], ["train"])
        reopened = Registry(registry.directory, config)
        self.assertEqual(reopened.current(), registry.current())
        current = reopened.current()
        current["task_experiences"].clear()
        self.assertEqual(len(reopened.current()["task_experiences"]), 1)

    def test_workflow_candidate_really_changes_role_calls_and_can_reduce_cost(self):
        config = configuration(False, True)
        registry, learner = self.setup_learning(config)
        proposal = learner.learn([trajectory()])["lanes"]["workflow"]
        paths = []

        def execute(task, version):
            state = {"has_transition": True, "needs_plan": False, "stalled": False}
            calls = list(iter_roles(version["graph"], config["features"], state))
            paths.append(calls)
            return 1, len(calls)

        report = learner.evaluate(proposal["candidate_id"], Evaluator(execute))
        self.assertEqual(report["status"], "published")
        self.assertNotEqual(paths[0], paths[1])
        self.assertLess(len(paths[1]), len(paths[0]))
        self.assertEqual(registry.current()["task_experiences"], [])

    def test_regression_on_first_pair_is_not_hidden_by_later_easy_task(self):
        config = configuration(True, False)
        config["validation_tasks"] += [{"task_id": "dev2", "split": "development"}]
        registry, learner = self.setup_learning(config)
        proposal = learner.learn([trajectory()])["lanes"]["task"]

        def scores(task, version):
            changed = bool(version["task_experiences"])
            if task["task_id"] == "dev":
                return (0 if changed else 1), 1
            return (1 if changed else 0), 1

        report = learner.evaluate(proposal["candidate_id"], Evaluator(scores))
        self.assertEqual(report["status"], "revision_pending")
        self.assertEqual(report["split_quality"]["development"]["candidate_mean"], 0)
        self.assertEqual(report["split_quality"]["development"]["count"], 1)

    def test_single_development_pair_is_provisional_not_heldout_evidence(self):
        registry, learner = self.setup_learning(configuration(True, False))
        initial = registry.current()
        proposal = learner.learn([trajectory()])["lanes"]["task"]

        def scores(task, version):
            changed = bool(version["task_experiences"])
            if task["split"] == "development":
                return (1 if changed else 0), 1
            return (0 if changed else .5), 1

        report = learner.evaluate(proposal["candidate_id"], Evaluator(scores))
        self.assertEqual(report["status"], "published")
        self.assertEqual(report["reason"], "one_pair_noninferior")
        self.assertNotEqual(registry.current(), initial)
        self.assertTrue(report["provisional"])

    def test_equal_quality_and_cost_can_publish_provisionally(self):
        registry, learner = self.setup_learning(configuration(True, False))
        proposal = learner.learn([trajectory()])["lanes"]["task"]
        report = learner.evaluate(proposal["candidate_id"], Evaluator(lambda task, version: (1, 1)))
        self.assertEqual(report["status"], "published")
        self.assertTrue(registry.current()["task_experiences"])
        self.assertFalse(report["heldout_benefit_proven"])

    def test_no_arbitrary_approval_boolean_or_misbound_execution_can_publish(self):
        registry, learner = self.setup_learning(configuration(True, False))
        proposal = learner.learn([trajectory()])["lanes"]["task"]

        class Approval:
            live = False
            def __call__(self, task, version):
                return {"approved": True}

        report = learner.evaluate(proposal["candidate_id"], Approval())
        self.assertEqual(report["status"], "inconclusive")
        self.assertEqual(registry.current()["task_experiences"], [])
        broken = Evaluator()
        broken.score = lambda task, version: (float("nan"), 1)
        self.assertEqual(learner.evaluate(proposal["candidate_id"], broken)["status"], "inconclusive")

    def test_engineering_failure_keeps_current_version(self):
        registry, learner = self.setup_learning(configuration(True, False))
        proposal = learner.learn([trajectory()])["lanes"]["task"]

        class Failed(Evaluator):
            def __call__(self, task, version):
                result = super().__call__(task, version)
                result["engineering_error"] = "desktop unavailable"
                return result

        report = learner.evaluate(proposal["candidate_id"], Failed())
        self.assertEqual(report["status"], "inconclusive")
        self.assertEqual(registry.current()["task_experiences"], [])

    def test_missing_predeclared_validation_blocks_without_calls(self):
        config = configuration(True, False)
        config["validation_tasks"] = []
        registry, learner = self.setup_learning(config)
        proposal = learner.learn([trajectory()])["lanes"]["task"]
        evaluator = Evaluator()
        self.assertEqual(learner.evaluate(proposal["candidate_id"], evaluator)["status"], "blocked_validation")
        self.assertEqual(evaluator.calls, [])
        changed = deepcopy(config)
        changed["validation_tasks"] = configuration()["validation_tasks"]
        with self.assertRaisesRegex(ValueError, "different arm"):
            Registry(registry.directory, changed)

    def test_sibling_rebase_requires_new_validation_and_preserves_both_lanes(self):
        registry, learner = self.setup_learning()
        proposals = learner.learn([trajectory()])["lanes"]
        first = learner.evaluate(proposals["task"]["candidate_id"], Evaluator())
        self.assertEqual(first["status"], "published")
        self.assertEqual(learner.evaluate(proposals["workflow"]["candidate_id"], Evaluator())["status"], "stale_parent")
        rebased = learner.rebase(proposals["workflow"]["candidate_id"])
        self.assertNotEqual(rebased["candidate_id"], proposals["workflow"]["candidate_id"])
        evaluator = Evaluator(lambda task, version: (1, 1 if version["graph"]["nodes"][1]["when"] == "stalled" else 2))
        report = learner.evaluate(rebased["candidate_id"], evaluator)
        self.assertEqual(report["status"], "published")
        self.assertEqual(len(evaluator.calls), 2)
        self.assertTrue(registry.current()["task_experiences"])
        self.assertTrue(registry.current()["collaboration_experiences"])

    def test_live_or_undeclared_clients_and_evaluators_are_blocked(self):
        config = configuration()
        registry = Registry(Path(self.temporary.name) / "guard", config)
        for client in (object(), type("Live", (), {"live": True})()):
            with self.assertRaises(ValueError):
                LearningFunction(config, registry, client)
        learner = LearningFunction(config, registry, Client())
        proposal = learner.learn([trajectory()])["lanes"]["task"]
        evaluator = Evaluator()
        evaluator.live = True
        with self.assertRaises(ValueError):
            learner.evaluate(proposal["candidate_id"], evaluator)
        self.assertEqual(evaluator.calls, [])

    def test_model_abstention_and_failure_do_not_disable_other_lane(self):
        client = Client(task=RuntimeError("fixture transport failure"),
                        workflow={"decision": "no_change", "reason": "insufficient evidence"})
        registry, learner = self.setup_learning(client=client)
        result = learner.learn([trajectory()])
        self.assertEqual(result["lanes"]["task"]["status"], "failed")
        self.assertEqual(result["lanes"]["workflow"]["status"], "no_change")
        self.assertEqual(registry.candidates(), [])

    def test_history_retrieval_displays_raw_evidence_and_records_provenance(self):
        config = configuration(True, False)

        class RetrievingClient(Client):
            def complete(self, role, messages):
                self.calls.append((role, deepcopy(messages)))
                if len(self.calls) == 1:
                    return {"decision": "no_change"}
                if len(messages) == 2:
                    return {"decision": "retrieve", "task_ids": ["train"]}
                return task_proposal()

        client = RetrievingClient()
        registry, learner = self.setup_learning(config, client)
        learner.learn([trajectory()])
        result = learner.learn([trajectory("train2")])["lanes"]["task"]
        self.assertEqual(result["history_retrievals"], [["train"]])
        self.assertEqual(result["status"], "proposed")
        retrieved = json.loads(client.calls[-1][1][-1]["content"])["training_trajectories"]
        self.assertEqual(retrieved["train"], trajectory())
        candidate = registry.candidates()[0]
        self.assertEqual(candidate["version"]["training_task_ids"], ["train", "train2"])
        self.assertEqual(candidate["source_task_ids"], ["train"])
        self.assertTrue(any(item["event"] == "history_retrieved" for item in registry.history()))

    def test_index_alone_cannot_authorize_historical_source_citation(self):
        client = Client(task={"decision": "no_change"})
        registry, learner = self.setup_learning(configuration(True, False), client)
        learner.learn([trajectory()])
        client.replies["learn_task"] = task_proposal()
        result = learner.learn([trajectory("train2")])["lanes"]["task"]
        self.assertEqual(result["status"], "repair_pending")
        self.assertEqual(registry.candidates(), [])

    def test_retrieval_is_training_only_and_bounded(self):
        class Looper(Client):
            def complete(self, role, messages):
                self.calls.append((role, deepcopy(messages)))
                return {"decision": "retrieve", "task_ids": ["dev"]}

        client = Looper()
        registry, learner = self.setup_learning(configuration(True, False), client)
        self.assertEqual(learner.learn([trajectory()])["lanes"]["task"]["status"], "failed")
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(registry.candidates(), [])

    def test_stop_after_first_learning_call_prevents_other_lane(self):
        stopped = []

        class StoppingClient(Client):
            def complete(self, role, messages):
                result = super().complete(role, messages)
                stopped.append(True)
                return result

        client = StoppingClient()
        registry, _ = self.setup_learning(client=client)
        learner = LearningFunction(configuration(), registry, client, stop_requested=lambda: bool(stopped))
        with self.assertRaises(LearningStopped):
            learner.learn([trajectory()])
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(registry.current()["task_experiences"], [])

    def test_stop_during_validation_retains_partial_evidence_without_publication(self):
        stopped = []
        registry, _ = self.setup_learning(configuration(True, False))
        learner = LearningFunction(configuration(True, False), registry, Client(), stop_requested=lambda: bool(stopped))
        proposal = learner.learn([trajectory()])["lanes"]["task"]

        class StoppingEvaluator(Evaluator):
            def __call__(self, task, version):
                result = super().__call__(task, version)
                stopped.append(True)
                return result

        evaluator = StoppingEvaluator()
        with self.assertRaises(LearningStopped):
            learner.evaluate(proposal["candidate_id"], evaluator)
        self.assertEqual(len(evaluator.calls), 1)
        evaluation = registry.candidates()[0]["evaluations"][0]
        self.assertEqual(evaluation["status"], "stopped")
        self.assertIn("baseline", evaluation["pairs"][0])
        self.assertNotIn("candidate", evaluation["pairs"][0])
        self.assertEqual(registry.current()["task_experiences"], [])


if __name__ == "__main__":
    unittest.main()
