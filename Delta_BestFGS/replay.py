"""Replay the global frontier on archived public measurements. No model or shell calls."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

PROJECT = Path(__file__).resolve().parent
sys.path[:0] = [str(PROJECT / "src"), str(PROJECT.parent)]
# Shared PPM and archive readers allow both search implementations to use the
# same underlying pixels and terminal receipts. The MCTS selector is never called.
from Delta_MCTS.replay import ARCHIVE, fingerprint, ppm_grid, ppm_stats, receipt
from evidence_bestfgs.best_first import SemanticBestFirstGraphSearch
from evidence_bestfgs.models import (CommandResult, CommandSpec, EnvironmentSnapshot,
                                     ExecutionOutcome, MacroAction, SearchGraph,
                                     StructuredContext, TaskSpec)
from evidence_bestfgs.route_evidence import PREFIX
from evidence_bestfgs.rules import TaskRuleStore
from evidence_bestfgs.search_core import SearchConfig


def action(name, *, premises=(), observations=(), intent="explore"):
    return MacroAction.create(
        name=name, rationale=name, semantic_direction_id=name, semantic_direction_label=name,
        commands=(CommandSpec((name,), name),), intent=intent,
        verification_commands=((CommandSpec(("verify_" + name,), "Check the proposed output"),)
                               if intent == "candidate" else ()),
        evidence_conditions=premises, observation_keys=observations,
    )


def pick(task, snapshot, key, ordered, recheck, events, mode):
    config = SearchConfig(use_route_evidence=mode != "disabled", rank_route_evidence=mode == "ranked")
    engine = SemanticBestFirstGraphSearch(environment=None, policy=None,
                                          rule_store=TaskRuleStore(task.task_id), search_config=config)
    for source, _, value, _ in events:
        probe = action(source, observations=(key,))
        stdout = PREFIX + json.dumps({"key": key, "value": value})
        outcome = ExecutionOutcome(snapshot, snapshot, probe,
                                   (CommandResult(probe.commands[0], 0, stdout, "", 0.0),))
        if engine.route_evidence is not None and len(engine.route_evidence.observe(outcome)) != 1:
            raise ValueError(f"Unexpected duplicate or rejected observation from {source}")

    graph = SearchGraph()
    root = graph.add_root(StructuredContext(task.goal), snapshot)
    root.expansion_batches = 100  # Fixed candidate set; no model expansion in any arm.
    for option in (*ordered, recheck):
        node, _, _ = graph.add_or_merge_child(
            parent=root, context=StructuredContext(task.goal, environment_summary=option.name),
            snapshot=snapshot, action=action("open_" + option.name),
            terminal=False, semantic_coverage_rate=0.0, applicable_rule_ids=(),
        )
        node.expansion_batches = 100
        node.pending_actions.append(option)
    node, path = engine._select(graph, task, iteration=1)
    if node is None or len(path) != 1 or engine._frontier_size != 3:
        raise AssertionError("The replay must compare three actions at different frontier nodes")
    selected = engine._take_pending_action(node, max_tool_calls=2)
    return selected.name


def replay(task_name, digest, key, route_names, recheck_name, events, expected):
    task = TaskSpec.create(task_name)
    snapshot = EnvironmentSnapshot("public-input", "", digest, task_name)
    options = tuple(action(name, intent="candidate", premises=((key, value),))
                    for name, value in zip(route_names, (True, False)))
    recheck = action(recheck_name, observations=(key,))
    stages = []
    for i, (source, origin, value, measurement) in enumerate(events):
        choices = {}
        for order in (options, options[::-1]):
            choices[order[0].name] = result = {
                mode: pick(task, snapshot, key, order, recheck, events[:i+1], mode)
                for mode in ("disabled", "context_only", "ranked")
            }
            if result["disabled"] != result["context_only"] or result["ranked"] != expected[i]:
                raise AssertionError((task_name, source, result, expected[i]))
        stages.append(dict(source=source, origin=origin, measurement=measurement, observed_value=value,
                           choices_by_first_route=choices))
    return dict(input_sha256=digest, measured_key=key, stages=stages)


def path_tracing(archive):
    base = archive / "path-tracing/hld"
    a, b = base / "image.ppm", base / "reconstructed.ppm"
    e45, output = receipt(base, 45)
    logged = float(re.search(r"TOPshare=([\d.]+)%", output)[1]) / 100
    exact = ppm_stats(a, b)
    grid, n = ppm_grid(a, b)
    images = [p.relative_to(archive).as_posix() for p in (a, b)]
    routes = ("refine_upper_half", "refine_lower_half")
    check = "measure_ppm_stratified_grid"
    return replay("path-tracing", fingerprint(a, b), "upper_half_has_majority_of_squared_error",
                  routes, check, [
                      ("read_archived_E45", e45.relative_to(archive).as_posix(), logged > .5,
                       {"logged_top_share": logged}),
                      ("measure_full_ppm_token_stream", images, exact > .5, {"exact_top_share": exact}),
                      (check, images, grid > .5, {"grid_top_share": grid, "sampled_pixels": n}),
                  ], [routes[0], check, routes[1]])


def log_summary(archive):
    base = archive / "log-summary-date-ranges/hld"
    e3, sample = receipt(base, 3)
    e10, output = receipt(base, 10)
    levels, words = Counter(), Counter()
    for line in sample.splitlines():
        row = re.match(r"^\d+: \d{4}-\d{2}-\d{2} \d\d:\d\d:\d\d \[(ERROR|WARNING|INFO)\]", line)
        if row:
            levels[row[1]] += 1
            words.update(re.findall(r"\b(ERROR|WARNING|INFO)\b", line))
    if not levels:
        raise ValueError("Missing sample rows in E3")
    section = output.split("--- trap check: lines where a severity word appears outside the bracket tag ---", 1)[1]
    line = next(s for s in section.splitlines()
                if s.startswith("2025-08-06") and "[WARNING]" in s and "will ERROR" in s)
    routes = ("count_whole_line_keywords", "count_severity_fields")
    check = "inspect_independent_log_excerpt"
    return replay("log-summary-date-ranges", fingerprint(e3, e10),
                  "whole_line_keyword_counts_match_severity_fields", routes, check, [
                      ("compare_tag_and_body_E3", e3.relative_to(archive).as_posix(), words == levels,
                       {"sample_size": sum(levels.values()), "field_counts": levels, "word_counts": words}),
                      (check, e10.relative_to(archive).as_posix(), line.count("ERROR") == int("[ERROR]" in line),
                       {"bracketed_error": int("[ERROR]" in line), "whole_line_error": line.count("ERROR")}),
                  ], [routes[1], routes[1]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=PROJECT.parent / ARCHIVE)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = {
        "scope": "Fixed hand-authored proposals and receipt annotations; real archived input, real global selector. "
                 "Each decision prefix is evaluated independently in both route orders. No official solve or score.",
        "archive": ARCHIVE.as_posix() if args.archive == PROJECT.parent / ARCHIVE else str(args.archive),
        "path-tracing": path_tracing(args.archive), "log-summary-date-ranges": log_summary(args.archive),
    }
    content = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(content, encoding="utf-8")
    else:
        print(content, end="")
