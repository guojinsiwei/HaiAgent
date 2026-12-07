"""Offline behavioral checks for the ADAS archive and effect journal."""
import hashlib
import importlib
import json

import pytest


def search_types():
    try:
        module = importlib.import_module("adapters.adas_gui.search")
    except ModuleNotFoundError:
        module = None
    assert module is not None, "ADAS search implementation is required"
    return module.MetaAgentSearch, module.ResumeBlockedError


CODE = "def run(task, ctx):\n    ctx.finish('fixture')\n"
BETTER_CODE = "def run(task, ctx):\n    ctx.finish('changed')\n"


class ScriptedModel:
    def __init__(self, outputs=None):
        self.outputs = iter(outputs or [])
        self.calls = []

    def complete(self, role, messages, images=None, response_schema=None, phase="optimization"):
        self.calls.append({"role": role, "messages": list(messages), "phase": phase})
        return next(self.outputs)


def proposal(code=CODE, name="New design"):
    return {"thought": "A screenshot-driven controller.", "name": name, "code": code}


class Episodes:
    def __init__(self, generated_status="finished", generated_score=0.0):
        self.calls = []
        self.generated_status = generated_status
        self.generated_score = generated_score

    def __call__(self, code, candidate_id, split="opt"):
        self.calls.append((code, candidate_id, split))
        generated = candidate_id.startswith("gen_")
        return [{"episode_id": candidate_id + "-ep", "task_id": "task-opt", "repeat": 0,
                 "status": self.generated_status if generated else "finished",
                 "score": self.generated_score if generated else 1.0, "tokens": 12}]


def test_initial_archive_evaluates_every_seed_before_new_candidate(tmp_path):
    Search, _ = search_types()
    episodes = Episodes()
    archive = Search(ScriptedModel(), episodes, tmp_path, {"new_candidates": 0}).optimize()
    assert [entry["name"] for entry in archive] == [
        "Chain-of-Thought", "Self-Consistency with Chain-of-Thought", "Self-Refine (Reflexion)",
        "LLM Debate", "Step-back Abstraction", "Quality-Diversity", "Dynamic Assignment of Roles"]
    assert len(episodes.calls) == 7
    assert all(row["fitness"]["mean_score"] == 1.0 for row in archive)


def test_two_reflections_use_full_archive_and_archive_a_worse_zero(tmp_path):
    Search, _ = search_types()
    model = ScriptedModel([proposal(), proposal(), proposal(BETTER_CODE)])
    episodes = Episodes()
    archive = Search(model, episodes, tmp_path, {"new_candidates": 1}).optimize()
    assert len(archive) == 8
    final = archive[-1]
    assert final["fitness"]["mean_score"] == 0.0
    assert final["code"] == episodes.calls[-1][0] == BETTER_CODE
    assert final["code_sha256"] == hashlib.sha256(BETTER_CODE.encode()).hexdigest()
    assert [stage["stage"] for stage in final["stages"]] == ["proposed", "reflected_1", "reflected_2", "evaluated"]
    assert len(model.calls) == 3
    content = "\n".join(message["content"] for message in model.calls[0]["messages"])
    embedded = json.loads(content.split("ARCHIVE_JSON\n", 1)[1])
    for candidate in archive[:7]:
        assert candidate["name"] in content
        assert any(entry["code"] == candidate["code"] for entry in embedded)
    assert "fitness" in content
    saved = json.loads((tmp_path / "candidates" / final["candidate_id"] / "candidate.json").read_text())
    assert saved["code"] == BETTER_CODE
    assert (tmp_path / "candidates" / final["candidate_id"] / "code.py").read_text() == BETTER_CODE


def test_program_debug_evaluates_repaired_source_and_retains_original_stage(tmp_path):
    Search, _ = search_types()
    model = ScriptedModel([proposal(), proposal(), proposal(), proposal(BETTER_CODE)])
    episodes = Episodes()
    def evaluate(code, candidate_id, split="opt"):
        rows = episodes(code, candidate_id, split)
        if candidate_id.startswith("gen_") and code == CODE:
            rows[0].update(status="program_error", error="TypeError: wrong argument")
        return rows
    final = Search(model, evaluate, tmp_path, {"new_candidates": 1}).optimize()[-1]
    assert final["code"] == BETTER_CODE
    assert episodes.calls[-1][0] == BETTER_CODE
    assert len(model.calls) == 4
    assert [stage["code"] for stage in final["stages"] if stage["stage"] == "evaluated"] == [CODE, BETTER_CODE]


@pytest.mark.parametrize("status", ["budget_stop", "timeout", "environment_error"])
def test_nonprogram_failures_do_not_trigger_debug(tmp_path, status):
    Search, _ = search_types()
    model = ScriptedModel([proposal(), proposal(), proposal()])
    episodes = Episodes(generated_status=status)
    final = Search(model, episodes, tmp_path, {"new_candidates": 1}).optimize()[-1]
    assert len(model.calls) == 3
    assert final["evaluations"][0]["status"] == status


def test_malformed_generation_is_persisted_and_repairs_are_bounded(tmp_path):
    Search, _ = search_types()
    model = ScriptedModel([{"unexpected": "raw"}] * 6)
    episodes = Episodes()
    archive = Search(model, episodes, tmp_path, {"new_candidates": 1, "debug_max": 3}).optimize()
    assert len(archive) == 7
    assert len(model.calls) == 5
    assert len(episodes.calls) == 7
    record = json.loads((tmp_path / "candidates" / "gen_000000" / "candidate.json").read_text())
    assert record["status"] == "invalid"
    assert record["stages"][0]["raw_output"] == {"unexpected": "raw"}


def test_program_debug_is_bounded_and_no_untested_revision_is_archived(tmp_path):
    Search, _ = search_types()
    outputs = [proposal()] * 3 + [proposal(CODE + "# repair " + str(i) + "\n") for i in range(3)]
    episodes = Episodes(generated_status="program_error")
    archive = Search(ScriptedModel(outputs), episodes, tmp_path, {"new_candidates": 1}).optimize()
    generated_calls = [call for call in episodes.calls if call[1].startswith("gen_")]
    assert len(generated_calls) == 3
    assert archive[-1]["code"] == generated_calls[-1][0]
    assert archive[-1]["debug_exhausted"] is True


def test_completed_resume_does_not_repeat_seed_or_generation_effects(tmp_path):
    Search, _ = search_types()
    config = {"new_candidates": 1}
    first = Search(ScriptedModel([proposal()] * 3), Episodes(), tmp_path, config).optimize()
    episodes = Episodes()
    model = ScriptedModel()
    resumed = Search(model, episodes, tmp_path, config).optimize()
    assert resumed == first
    assert not episodes.calls and not model.calls


def test_resume_restores_consumed_shared_budget_and_rejects_changed_limits(tmp_path):
    Search, Blocked = search_types()
    from common.budget import Budget
    class BudgetModel(ScriptedModel):
        def __init__(self, budget, outputs=None):
            super().__init__(outputs)
            self.budget = budget
        def complete(self, *args, **kwargs):
            self.budget.consume("model_requests")
            return super().complete(*args, **kwargs)
    limits = {"model_requests": 10, "episodes": 20}
    first_budget = Budget(limits)
    first_model = BudgetModel(first_budget, [proposal()] * 3)
    episodes = Episodes()
    def evaluate(*args, **kwargs):
        first_budget.consume("episodes")
        return episodes(*args, **kwargs)
    Search(first_model, evaluate, tmp_path, {"new_candidates": 1}).optimize()
    resumed_budget = Budget(limits)
    Search(BudgetModel(resumed_budget), Episodes(), tmp_path, {"new_candidates": 1}).optimize()
    assert resumed_budget.snapshot()["used"] == {"model_requests": 3, "episodes": 8}
    with pytest.raises(Blocked):
        Search(BudgetModel(Budget({"model_requests": 100, "episodes": 20})), Episodes(),
               tmp_path, {"new_candidates": 1}).optimize()


def test_trusted_backend_error_is_not_repaired_as_candidate_code(tmp_path):
    Search, _ = search_types()
    model = ScriptedModel([proposal()] * 3)
    episodes = Episodes(generated_status="program_error")
    def evaluate(*args, **kwargs):
        rows = episodes(*args, **kwargs)
        rows[0]["error_kind"] = "environment_error"
        return rows
    result = Search(model, evaluate, tmp_path, {"new_candidates": 1}).optimize()[-1]
    assert len(model.calls) == 3
    assert not result["debug_exhausted"]
    assert result["evaluations"][0]["error_kind"] == "environment_error"


@pytest.mark.parametrize("effect", ["model", "evaluation"])
def test_unknown_effect_blocks_replay_and_keeps_generation_index(tmp_path, effect):
    Search, Blocked = search_types()
    model = ScriptedModel([proposal()] * 3)
    episodes = Episodes()
    if effect == "model":
        def fail_model(*args, **kwargs):
            raise RuntimeError("connection lost after send")
        model.complete = fail_model
    else:
        def fail_episode(*args, **kwargs):
            raise RuntimeError("worker lost after act")
        episodes = fail_episode
    with pytest.raises(RuntimeError):
        Search(model, episodes, tmp_path, {"new_candidates": 1}).optimize()
    with pytest.raises(Blocked):
        Search(ScriptedModel(), Episodes(), tmp_path, {"new_candidates": 1}).optimize()
    state = json.loads((tmp_path / "search_state.json").read_text())
    assert state["next_generation"] == 0
    assert state["pending"] is not None


def test_seed_role_topologies_share_images_and_execute_only_selected_action():
    search_types()
    seeds = importlib.import_module("adapters.adas_gui.seeds").get_init_archive()
    expected_calls = [1, 6, 2, 7, 2, 5, 2]
    expected_distinct_roles = [1, 6, 2, 4, 2, 2, 2]
    class Context:
        def __init__(self):
            self.calls, self.actions, self.finished = [], [], False
        def observe(self):
            return {"screenshot": "data:image/png;base64,Zml4dHVyZQ==", "history": [], "width": 100, "height": 100, "feedback": "ready"}
        def llm(self, role, messages, images=None, response_schema=None):
            self.calls.append((role, messages, images))
            return {"thinking": "fixture", "action": {"type": "finish"}, "correct": True, "principles": "principle", "choice": "GUI Navigator"}
        def act(self, action):
            self.actions.append(action)
            return self.observe()
        def finish(self, answer=None):
            self.finished = True
    for index, seed in enumerate(seeds):
        namespace = {}
        exec(seed["code"], namespace)
        ctx = Context()
        namespace["run"]({"instruction": "Complete fixture"}, ctx)
        assert ctx.finished and not ctx.actions
        assert len(ctx.calls) == expected_calls[index]
        assert len(set(call[0] for call in ctx.calls)) == expected_distinct_roles[index]
        assert all(call[2] == [ctx.observe()["screenshot"]] for call in ctx.calls)
