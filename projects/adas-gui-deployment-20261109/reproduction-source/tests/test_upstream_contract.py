"""Native deterministic characterization, not a paper/benchmark reproduction.

The native search body is AST-extracted; model/episode/bootstrap boundaries are
controlled offline doubles. No upstream module-level OpenAI client is imported.
"""
import ast
import copy
import hashlib
import json
import os
from pathlib import Path
import socket
from types import SimpleNamespace

import pytest


SEED_NAMES = [
    "Chain-of-Thought",
    "Self-Consistency with Chain-of-Thought",
    "Self-Refine (Reflexion)",
    "LLM Debate",
    "Step-back Abstraction",
    "Quality-Diversity",
    "Dynamic Assignment of Roles",
]


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("Native deterministic characterization must remain offline")

    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(socket.socket, "connect", blocked)


def _extract_native_definitions(relative_path, names, namespace):
    """Compile whitelisted definitions only; never import an upstream module."""
    base = Path(__file__).resolve().parents[1]
    path = base / "upstream" / "ADAS" / relative_path
    lock = json.loads((base / "upstream-lock.json").read_text(encoding="utf-8"))
    assert hashlib.sha256(path.read_bytes()).hexdigest() == lock["files"][relative_path]["sha256"]
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    selected = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            selected.append(node)
        elif (isinstance(node, ast.Assign) and len(node.targets) == 1
              and isinstance(node.targets[0], ast.Name) and node.targets[0].id in names):
            selected.append(node)
    # An upstream utility-code example inside a string is inert; actual imports
    # or a client constructor are not part of this compiled module.
    assert not any(isinstance(node, (ast.Import, ast.ImportFrom))
                   for definition in selected for node in ast.walk(definition))
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(path), "exec"), namespace)
    assert names <= namespace.keys()
    assert "client" not in namespace and "openai" not in namespace


@pytest.fixture
def native_deterministic_run(tmp_path):
    namespace = {"json": json}
    _extract_native_definitions("_mgsm/mgsm_prompt.py", {
        "EXAMPLE", "COT", "COT_SC", "Reflexion", "LLM_debate", "Take_a_step_back",
        "QD", "Role_Assignment", "system_prompt", "base", "Reflexion_prompt_1",
        "Reflexion_prompt_2", "get_init_archive", "get_prompt", "get_reflexion_prompt",
    }, namespace)
    initial_codes = [row["code"] for row in namespace["get_init_archive"]()]
    proposals = [{"thought": "Fixture controlled design", "name": "Fixture lower-score design",
                  "reflection": stage,
                  "code": "def forward(self, taskInfo):\n    return " + repr(stage) + "\n"}
                 for stage in ("draft", "reflection one", "reflection two")]
    scripted = iter(proposals)
    meta_calls, evaluations = [], []

    def meta_response(messages, model):
        assert model == "offline-fixture"
        meta_calls.append(copy.deepcopy(messages))
        return copy.deepcopy(next(scripted))

    def evaluate(args, code):
        assert code in initial_codes or code == proposals[-1]["code"]
        scores = [1, 1, 1, 1] if code in initial_codes else [1, 0, 0, 0]
        evaluations.append({"code": code, "scores": scores})
        return scores

    def deterministic_fitness(scores):
        # This replaces expensive, unseeded bootstrap with a transparent fixture
        # summary. It does not characterize bootstrap statistics or MGSM scores.
        percent = 100 * sum(scores) / len(scores)
        return f"95% Bootstrap Confidence Interval: ({percent:.1f}%, {percent:.1f}%), Median: {percent:.1f}%"

    namespace.update(os=os, np=SimpleNamespace(mean=lambda xs: sum(xs) / len(xs)),
                     SEARCHING_MODE=True, get_json_response_from_gpt_reflect=meta_response,
                     evaluate_forward_fn=evaluate, bootstrap_confidence_interval=deterministic_fitness)
    _extract_native_definitions("_mgsm/search.py", {"search"}, namespace)
    args = SimpleNamespace(save_dir=str(tmp_path / "native"), expr_name="fixture",
                           n_generation=1, debug_max=3, model="offline-fixture")
    reflection_prompts = namespace["get_reflexion_prompt"](None)
    # This is the author's AST-extracted search(), not a rewritten search loop.
    namespace["search"](args)
    archive = json.loads((tmp_path / "native" / "fixture_run_archive.json").read_text())
    return SimpleNamespace(archive=archive, evaluations=evaluations, meta_calls=meta_calls,
                           proposals=proposals, reflection_prompts=reflection_prompts,
                           persisted_path=tmp_path / "native" / "fixture_run_archive.json")


def test_native_deterministic_characterization_evaluates_all_seeds_first(native_deterministic_run):
    result = native_deterministic_run
    assert [row["name"] for row in result.archive[:7]] == SEED_NAMES
    assert [row["generation"] for row in result.archive[:7]] == ["initial"] * 7
    assert [row["scores"] for row in result.evaluations[:7]] == [[1, 1, 1, 1]] * 7
    assert [row["code"] for row in result.evaluations[:7]] == [row["code"] for row in result.archive[:7]]
    # The first meta request observes every already-evaluated native seed.
    prompt = result.meta_calls[0][1]["content"]
    text = prompt.split("Here is the archive of the discovered architectures:", 1)[1].lstrip()
    embedded, _ = json.JSONDecoder().raw_decode(text)
    assert embedded == result.archive[:7]


def test_native_deterministic_characterization_two_reflections_keep_worse_candidate(native_deterministic_run):
    result = native_deterministic_run
    assert len(result.archive) == 8
    assert len(result.meta_calls) == 3
    assert [len(call) for call in result.meta_calls] == [2, 4, 6]
    assert [message["role"] for message in result.meta_calls[-1]] == [
        "system", "user", "assistant", "user", "assistant", "user"]
    assert ast.literal_eval(result.meta_calls[1][-2]["content"])["code"] == result.proposals[0]["code"]
    assert ast.literal_eval(result.meta_calls[2][-2]["content"])["code"] == result.proposals[1]["code"]
    assert result.meta_calls[1][-1]["content"] == result.reflection_prompts[0]
    assert result.meta_calls[2][-1]["content"] == result.reflection_prompts[1]
    assert len(result.evaluations) == 8
    final = result.archive[-1]
    assert final["generation"] == 1
    assert final["name"] == "Fixture lower-score design"
    assert final["code"] == result.proposals[-1]["code"] == result.evaluations[-1]["code"]
    assert result.evaluations[-1]["scores"] == [1, 0, 0, 0]
    assert "Median: 25.0%" in final["fitness"]
    assert all("Median: 100.0%" in row["fitness"] for row in result.archive[:7])
    assert "reflection" not in final
    assert json.loads(result.persisted_path.read_text())[7]["code"] == result.evaluations[-1]["code"]


def test_native_deterministic_characterization_matches_adapter_legal_score_drop(native_deterministic_run, tmp_path):
    native = native_deterministic_run
    assert len(native.archive) == 8
    from adapters.adas_gui.search import MetaAgentSearch

    model_calls = []
    stages = iter(["draft", "reflection one", "reflection two"])

    def complete(role, messages, **kwargs):
        stage = next(stages)
        model_calls.append(copy.deepcopy(messages))
        return {"thought": "Fixture controlled design", "name": "Fixture lower-score design",
                "code": "def run(task, ctx):\n    ctx.finish(" + repr(stage) + ")\n"}

    evaluations = []

    def evaluate(code, candidate_id, split="opt"):
        scores = [1, 0, 0, 0] if candidate_id.startswith("gen_") else [1, 1, 1, 1]
        evaluations.append({"code": code, "scores": scores})
        return [{"episode_id": candidate_id + "-" + str(index), "task_id": "fixture-" + str(index),
                 "repeat": 0, "status": "finished", "score": score, "tokens": 1}
                for index, score in enumerate(scores)]

    adapted = MetaAgentSearch(SimpleNamespace(complete=complete), evaluate, tmp_path / "adapted",
                              {"new_candidates": 1}).optimize()
    assert [row["name"] for row in adapted] == [row["name"] for row in native.archive]
    assert [row["generation"] for row in adapted] == [row["generation"] for row in native.archive]
    assert [row["fitness"]["mean_score"] for row in adapted] == [1.0] * 7 + [0.25]
    assert [row["scores"] for row in evaluations] == [row["scores"] for row in native.evaluations]
    assert len(model_calls) == len(native.meta_calls) == 3
    assert adapted[-1]["code"] == evaluations[-1]["code"]
    embedded = json.loads(model_calls[0][1]["content"].split("ARCHIVE_JSON\n", 1)[1])
    assert [row["name"] for row in embedded] == SEED_NAMES
    assert all("code" in row and "fitness" in row for row in embedded)
