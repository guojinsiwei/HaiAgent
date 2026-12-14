"""Offline, paired selector replay on two public-input Terminal-Bench trajectories.

Run with Python 3.10+ from any directory. The candidates and the translation of
measurements into Boolean guards are hand-authored. No learned policy, official
grader, model calls or historical shell commands are executed by this replay.
"""

import argparse
from collections import Counter
import csv
from dataclasses import dataclass
import hashlib
from itertools import islice, zip_longest
import json
from pathlib import Path
import re
import sys

PROJECT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT / "src"))
from evidence_mcts.mcts import CoverageGuidedMCTS, MCTSConfig
from evidence_mcts.models import (
    CommandResult, CommandSpec, EnvironmentSnapshot, ExecutionOutcome, MacroAction,
    SearchNode, StructuredContext,
)
from evidence_mcts.rules import TaskRuleStore

ARCHIVE = Path("projects/hld-recuris-expansion-20261020/audit-three-20261021")


def receipt(arm, number):
    path, = (arm / "agent/live/kz").glob(f"*-evidence/E{number}.json")
    record = json.loads(path.read_text(encoding="utf-8"))["evidence"]
    if not record["executed"] or not record["complete"]:
        raise ValueError(f"Incomplete source receipt {path}")
    return path, record["stdout"]


def fingerprint(*paths):
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.name.encode())
        digest.update(path.stat().st_size.to_bytes(8, "big"))
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1 << 20), b""):
                digest.update(chunk)
    return digest.hexdigest()


def candidate(name, key, expected):
    return MacroAction.create(
        name=name, rationale="Hand-authored alternative", semantic_direction_id=name,
        semantic_direction_label=name, commands=(CommandSpec((name,), name),),
        intent="candidate", evidence_conditions=((key, expected),),
    )


def probe(name, key):
    return MacroAction.create(
        name=name, rationale="Read-only measurement", semantic_direction_id=name,
        semantic_direction_label=name, commands=(CommandSpec((name,), name),),
        intent="explore", observation_keys=(key,),
    )


@dataclass
class Measurement:
    source: str
    origin: str
    value: bool
    details: dict
    expected_winner: str


def selections(task, digest, key, routes, readout, measurements):
    """Run the real pending-action selector twice on identical ordered queues."""
    snapshot = EnvironmentSnapshot("public-input", "", digest, task)
    paired = [
        CoverageGuidedMCTS(environment=None, policy=None, rule_store=TaskRuleStore(task),
                           mcts_config=MCTSConfig(use_route_evidence=enabled))
        for enabled in (False, True)
    ]
    stages = []
    for m in measurements:
        measurement = probe(m.source, key)
        # Reconstruct the typed read-only command receipt in memory. The raw
        # traffic predates this protocol; its new annotation is exposed here.
        line = "MCTS_OBSERVATION " + json.dumps({"key": key, "value": m.value})
        outcome = ExecutionOutcome(snapshot, snapshot, measurement,
                                   (CommandResult(measurement.commands[0], 0, line, "", 0.0),))
        order_check = {}
        for engine in paired:
            if len(engine.route_evidence.observe(outcome)) != 1:
                raise AssertionError(f"{m.source}: observation rejected or duplicated")
        for ordered in (routes, tuple(reversed(routes))):
            winners = []
            for engine in paired:
                node = SearchNode("root", StructuredContext(task), snapshot,
                                  pending_actions=[*ordered, readout])
                selected = engine._take_pending_action(node, max_tool_calls=1)
                winners.append(selected.name if selected else None)
            if winners != [ordered[0].name, m.expected_winner]:
                raise AssertionError(f"{task} at {m.source}: {winners}, expected {m.expected_winner}")
            order_check[ordered[0].name] = {"disabled": winners[0], "enabled": winners[1]}
        ledger = paired[1].route_evidence
        stages.append({
            "input": m.origin, "probe": m.source, "measurement": m.details, "guard_value": m.value,
            "evidence": ledger.panel(digest), "by_first_proposed_route": order_check,
            "candidate_rank": {r.name: ledger.rank(digest, r.evidence_conditions) for r in routes},
        })
    return stages


def ppm_stats(target, reconstruction):
    """Read all P3 channels independent of line breaks; calculate exact half-image SSE."""
    def tokens(stream):
        for line in stream:
            yield from line.partition(b"#")[0].split()

    with target.open("rb") as f, reconstruction.open("rb") as g:
        left, right = tokens(f), tokens(g)
        header = list(islice(left, 4))
        if header != list(islice(right, 4)) or header[0] != b"P3":
            raise ValueError("Incompatible P3 headers")
        width, height, maxval = map(int, header[1:])
        if min(width, height, maxval) <= 0:
            raise ValueError("Invalid P3 dimensions or maxval")
        total = []
        for rows in (height // 2, height - height // 2):
            error = 0
            for _ in range(width * rows * 3):
                a, b = int(next(left)), int(next(right))
                error += (a - b) ** 2
            total.append(error)
        if next(left, None) is not None or next(right, None) is not None:
            raise ValueError("Unexpected extra P3 data")
    return total[0] / sum(total)


def ppm_grid(target, reconstruction):
    """Independent estimator on this recorder's one-pixel-per-line P3s."""
    with target.open("rb") as f, reconstruction.open("rb") as g:
        header = [f.readline().split() for _ in range(3)]
        if header != [g.readline().split() for _ in range(3)] or header[0] != [b"P3"]:
            raise ValueError("Grid probe does not support this P3 layout")
        width, height = map(int, header[1])
        indices = (row * width + col for row in range(8, height, 17)
                   for col in range(8, width, 17))
        sample_at = next(indices, None)
        energy = [0, 0]
        samples = 0
        count = 0
        for count, (a, b) in enumerate(zip_longest(f, g), start=1):
            if a is None or b is None:
                raise ValueError("Unequal pixel counts")
            if count - 1 == sample_at:
                a_rgb, b_rgb = a.split(), b.split()
                if len(a_rgb) != 3 or len(b_rgb) != 3:
                    raise ValueError("Expected one pixel per sample line")
                half = int(sample_at // width >= height // 2)
                energy[half] += sum((int(u) - int(v)) ** 2 for u, v in zip(a_rgb, b_rgb))
                samples += 1
                sample_at = next(indices, None)
        if count != width * height or sample_at is not None:
            raise ValueError("Wrong image extent")
    return energy[0] / sum(energy), samples


def path_tracing(root):
    base = root / "path-tracing/hld"
    target, reconstruction = base / "image.ppm", base / "reconstructed.ppm"
    origin, output = receipt(base, 45)
    historical = float(re.search(r"TOPshare=([\d.]+)%", output)[1]) / 100
    exact = ppm_stats(target, reconstruction)
    sample, n = ppm_grid(target, reconstruction)
    key = "upper_half_has_majority_of_squared_error"
    upper, lower = (candidate(name, key, value) for name, value in
                    (("refine_upper_half", True), ("refine_lower_half", False)))
    grid = probe("measure_ppm_stratified_grid", key)
    files = ", ".join(p.relative_to(root).as_posix() for p in (target, reconstruction))
    measurements = [
        Measurement("read_archived_E45", origin.relative_to(root).as_posix(), historical > 0.5,
                    {"reported_top_share": historical}, upper.name),
        Measurement("measure_full_ppm_token_stream", files, exact > 0.5,
                    {"exact_top_share": exact}, grid.name),
        Measurement(grid.name, files, sample > 0.5,
                    {"sampled_top_share": sample, "sampled_pixels": n}, lower.name),
    ]
    stages = selections("path-tracing", fingerprint(target, reconstruction), key,
                        (upper, lower), grid, measurements)
    # Historical audit read only after the paired selector test.
    archived = json.loads((root / "replay-results.json").read_text(encoding="utf-8"))
    reference = archived["path"]["hld"]["squared_error_top_share"]
    if abs(reference - exact) > 1e-10:
        raise AssertionError("Independent computation disagrees with archived audit")
    return {"stages": stages, "posthoc_check": {"file": "replay-results.json", "share": reference}}


def log_summary(root):
    base = root / "log-summary-date-ranges"
    e3, sample = receipt(base / "hld", 3)
    e10, grep = receipt(base / "hld", 10)
    levels, words = Counter(), Counter()
    for line in sample.splitlines():
        match = re.match(r"^\d+: \d{4}-\d{2}-\d{2} \d\d:\d\d:\d\d \[(ERROR|WARNING|INFO)\]", line)
        if match:
            levels[match[1]] += 1
            words.update(re.findall(r"\b(ERROR|WARNING|INFO)\b", line))
    if not levels:
        raise ValueError("Missing log rows in E3")
    # Independent sample in E10 from the 08-06 trap check; the E3 log is 08-05.
    trap_marker = "--- trap check: lines where a severity word appears outside the bracket tag ---"
    trap_section = grep.split(trap_marker, 1)[1]
    trap = next(line for line in trap_section.splitlines()
                if line.startswith("2025-08-06") and "[WARNING]" in line and "will ERROR" in line)
    day = grep.split("--- raw grep counts on the 7d boundary", 1)[0]
    count_today = int(re.search(r"(\d+)\s+\[ERROR\]", day)[1])
    key = "whole_line_keyword_counts_match_severity_fields"
    keyword, field = (candidate(name, key, value) for name, value in
                      (("count_whole_line_keywords", True), ("count_severity_fields", False)))
    verify = probe("inspect_independent_log_excerpt", key)
    measurements = [
        Measurement("compare_tag_and_body_E3", e3.relative_to(root).as_posix(), words == levels,
                    {"sample_size": sum(levels.values()), "field_counts": levels,
                     "whole_line_counts": words}, field.name),
        Measurement(verify.name, e10.relative_to(root).as_posix(),
                    trap.count("ERROR") == int("[ERROR]" in trap),
                    {"counterexample": trap, "bracket_grep_today_error": count_today}, field.name),
    ]
    stages = selections("log-summary-date-ranges", fingerprint(e3, e10), key,
                        (keyword, field), verify, measurements)
    totals = {}
    for arm in ("hld", "recuris"):
        with (base / arm / "summary.csv").open(encoding="utf-8", newline="") as stream:
            totals[arm] = int(next(r["count"] for r in csv.DictReader(stream)
                                   if r["period"] == "today" and r["severity"] == "ERROR"))
    if totals["hld"] != count_today or totals["recuris"] <= count_today:
        raise AssertionError("Unexpected relationship with the archived submitted counts")
    return {"stages": stages, "posthoc_check": {"files": "log-summary-date-ranges/{hld,recuris}/summary.csv",
                                                "submitted_today_error_counts": totals}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=PROJECT.parent / ARCHIVE,
                        help="Directory containing the three-task historical audit")
    args = parser.parse_args()
    print(json.dumps({
        "scope": "Same ordered hand-authored candidates and replayed measurements with/without route priority. "
                 "No task solving or scoring. The original controllers did not receive these new annotations.",
        "source_root": ARCHIVE.as_posix() if args.archive == PROJECT.parent / ARCHIVE else str(args.archive),
        "path-tracing": path_tracing(args.archive),
        "log-summary-date-ranges": log_summary(args.archive),
    }, indent=2, ensure_ascii=False))
