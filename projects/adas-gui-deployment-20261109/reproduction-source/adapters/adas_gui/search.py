"""Full-archive ADAS search with a durable before-effect journal.

GUI adaptation policies differ deliberately from the upstream math loop:
legitimate zero scores never cause debug, and every debug revision is evaluated
before its source/hash/fitness can enter the archive. At most three total
validation/evaluation attempts allow two localized repairs. A debug_max of zero
disables repair while retaining one evaluation. Unknown effects refuse replay.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
from pathlib import Path

from .prompts import CANDIDATE_SCHEMA, get_debug_prompt, get_prompt, get_reflexion_prompt
from .seeds import get_init_archive


class ResumeBlockedError(RuntimeError):
    """An unresolved effect or incompatible checkpoint prevents safe replay."""


def _hash(code):
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") == serialized:
        return
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(serialized)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


class MetaAgentSearch:
    def __init__(self, model, evaluate, output_dir, config):
        self.model, self.evaluate = model, evaluate
        self.output_dir = Path(output_dir)
        self.config = dict(config or {})
        self.config.setdefault("new_candidates", 1)
        self.config.setdefault("debug_max", 3)
        for name in ("new_candidates", "debug_max"):
            value = self.config[name]
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(name + " must be a nonnegative integer")
        if self.config["debug_max"] > 3:
            raise ValueError("debug_max cannot exceed the ADAS bound of three attempts")
        self.state_path = self.output_dir / "search_state.json"
        self.state = None

    def _budget(self):
        budget = getattr(self.model, "budget", None)
        return budget.snapshot() if budget is not None else None

    def _archive(self):
        return [row for row in self.state["candidates"] if row["status"] == "evaluated"]

    def _save(self):
        self.state["budget"] = self._budget()
        # State is authoritative. Derived review artifacts are regenerated on resume.
        _write(self.state_path, self.state)
        _write(self.output_dir / "archive.json", self._archive())
        for candidate in self.state["candidates"]:
            directory = self.output_dir / "candidates" / candidate["candidate_id"]
            _write(directory / "candidate.json", candidate)
            code_path = directory / "code.py"
            if isinstance(candidate.get("code"), str):
                code_path.write_text(candidate["code"], encoding="utf-8", newline="\n")
            elif code_path.exists():
                code_path.unlink()
            for index, stage in enumerate(candidate["stages"]):
                prefix = f"{index:03d}_{stage['stage']}"
                _write(directory / "stages" / (prefix + ".json"), stage)
                if isinstance(stage.get("code"), str):
                    (directory / "stages" / (prefix + ".py")).write_text(
                        stage["code"], encoding="utf-8", newline="\n")

    def _load(self):
        seeds = get_init_archive()
        signature = [{"name": row["name"], "code_sha256": _hash(row["code"])} for row in seeds]
        if self.state_path.exists():
            self.state = json.loads(self.state_path.read_text(encoding="utf-8"))
            if self.state.get("version") != 1 or self.state.get("config") != self.config:
                raise ResumeBlockedError("search config changed; use a separate output directory")
            if self.state.get("seed_signature") != signature:
                raise ResumeBlockedError("initial architectures changed since checkpoint")
            if self.state.get("pending") is not None:
                raise ResumeBlockedError("pending model/evaluation outcome is unknown; automatic replay refused")
            saved_budget = self.state.get("budget")
            if saved_budget is not None:
                budget = getattr(self.model, "budget", None)
                if budget is None:
                    raise ResumeBlockedError("cannot discard the persisted model budget")
                try:
                    budget.restore(saved_budget)
                except (AttributeError, ValueError) as error:
                    raise ResumeBlockedError("persisted budget cannot be safely restored") from error
        else:
            self.state = {"version": 1, "config": self.config, "seed_signature": signature,
                          "next_generation": 0, "pending": None, "candidates": [], "budget": self._budget()}
            for index, seed in enumerate(seeds):
                row = dict(seed, candidate_id=f"seed_{index:03d}", generation="initial", origin="seed",
                           status="new", code_sha256=_hash(seed["code"]), stages=[])
                row["stages"].append({"stage": "seed", "raw_output": copy.deepcopy(seed),
                                      "code": seed["code"], "code_sha256": row["code_sha256"]})
                self.state["candidates"].append(row)
        self._save()

    def _begin(self, candidate, kind, **extra):
        self.state["pending"] = {"candidate_id": candidate["candidate_id"], "kind": kind, **extra}
        self._save()

    def _model_stage(self, candidate, stage_name, instruction=None):
        system, prompt = get_prompt(self._archive())
        messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
        for stage in candidate["stages"]:
            if stage["stage"] in ("proposed", "reflected_1", "reflected_2", "debugged"):
                if stage.get("instruction") is not None:
                    messages.append({"role": "user", "content": stage["instruction"]})
                messages.append({"role": "assistant", "content": json.dumps(stage["raw_output"], ensure_ascii=False)})
        if instruction is not None:
            messages.append({"role": "user", "content": instruction})
        self._begin(candidate, "model", stage=stage_name)
        try:
            raw = self.model.complete("Meta Agent Search", messages, response_schema=CANDIDATE_SCHEMA,
                                      phase="optimization")
        except BaseException as error:
            self.state["pending"]["error"] = str(error)
            self._save()
            raise
        # Preserve malformed JSON objects verbatim. Never retain previous code on a bad revision.
        stage = {"stage": stage_name, "instruction": instruction, "raw_output": copy.deepcopy(raw)}
        for key in ("thought", "name", "code"):
            value = raw.get(key) if isinstance(raw, dict) else None
            candidate[key] = value if isinstance(value, str) else None
        if isinstance(candidate["code"], str):
            candidate["code_sha256"] = _hash(candidate["code"])
            stage.update(code=candidate["code"], code_sha256=candidate["code_sha256"])
        else:
            candidate["code_sha256"] = None
        if stage_name == "debugged":
            stage["attempt"] = 1 + sum(row["stage"] == "debugged" for row in candidate["stages"])
        candidate["stages"].append(stage)
        candidate["status"] = "in_progress"
        self.state["pending"] = None
        self._save()

    @staticmethod
    def _validation(candidate):
        for key in ("thought", "name", "code"):
            if not isinstance(candidate.get(key), str) or not candidate[key].strip():
                return "Model response requires nonempty string " + key
        from common.isolation import validate_candidate
        try:
            validate_candidate(candidate["code"])
        except (SyntaxError, ValueError, TypeError) as error:
            return str(error)
        return None

    def _evaluate(self, candidate):
        source = candidate["code"]
        self._begin(candidate, "evaluation", code_sha256=_hash(source), split="opt")
        try:
            rows = self.evaluate(source, candidate["candidate_id"], split="opt")
            if not isinstance(rows, list) or not rows:
                raise ValueError("evaluation requires nonempty episode rows")
            for row in rows:
                if not isinstance(row, dict) or not all(key in row for key in (
                        "episode_id", "task_id", "repeat", "status", "score", "tokens")):
                    raise ValueError("invalid episode result schema")
                for key in ("score", "tokens"):
                    if isinstance(row[key], bool) or not isinstance(row[key], (int, float)) or not math.isfinite(row[key]):
                        raise ValueError("episode " + key + " must be finite numeric")
        except BaseException as error:
            self.state["pending"]["error"] = str(error)
            self._save()
            raise
        candidate["evaluations"] = copy.deepcopy(rows)
        candidate["stages"].append({"stage": "evaluated", "code": source, "code_sha256": _hash(source),
                                    "raw_output": copy.deepcopy(rows), "evaluations": copy.deepcopy(rows)})
        self.state["pending"] = None
        self._save()
        return rows

    @staticmethod
    def _localized_errors(rows):
        errors = []
        for row in rows:
            kind = row.get("error_kind")
            if row["status"] == "interface_error" or (row["status"] == "program_error" and
                    kind in (None, "candidate_error", "interface_error")):
                errors.append(row.get("error", kind or row["status"]))
        return errors

    def _evaluate_and_debug(self, candidate):
        max_repairs = max(1, self.config["debug_max"]) - 1
        while True:
            error = self._validation(candidate)
            repairs = sum(stage["stage"] == "debugged" for stage in candidate["stages"])
            rows = None
            if error is None:
                latest = candidate["stages"][-1]
                if latest["stage"] == "evaluated" and latest["code_sha256"] == candidate["code_sha256"]:
                    rows = latest["evaluations"]
                else:
                    rows = self._evaluate(candidate)
                localized = self._localized_errors(rows)
                if not localized or repairs >= max_repairs:
                    candidate["status"] = "evaluated"
                    candidate["debug_exhausted"] = bool(localized)
                    statuses = {}
                    for row in rows:
                        statuses[row["status"]] = statuses.get(row["status"], 0) + 1
                    candidate["fitness"] = {"mean_score": sum(row["score"] for row in rows) / len(rows),
                                            "tokens": sum(row["tokens"] for row in rows),
                                            "episodes": len(rows), "status_counts": statuses,
                                            "split": "opt"}
                    self._save()
                    return
                error = "\n".join(str(value) for value in localized)
            if repairs >= max_repairs:
                candidate["status"] = "invalid"
                candidate["validation_error"] = error
                self._save()
                return
            candidate["validation_error"] = error
            self._model_stage(candidate, "debugged", get_debug_prompt(error))

    def optimize(self) -> list[dict]:
        self._load()
        # Initialize ALL seven seeds, including those missing fitness after an interruption.
        for candidate in self.state["candidates"][:7]:
            if candidate["status"] != "evaluated":
                self._evaluate_and_debug(candidate)
                if candidate["status"] != "evaluated":
                    raise RuntimeError("initial candidate could not be evaluated: " + candidate["candidate_id"])
        while self.state["next_generation"] < self.config["new_candidates"]:
            generation = self.state["next_generation"]
            candidate_id = f"gen_{generation:06d}"
            candidate = next((row for row in self.state["candidates"] if row["candidate_id"] == candidate_id), None)
            if candidate is None:
                candidate = {"candidate_id": candidate_id, "generation": generation + 1, "origin": "generated",
                             "status": "new", "stages": []}
                self.state["candidates"].append(candidate)
                self._save()
            if candidate["status"] not in ("evaluated", "invalid"):
                previous = self._archive()[-1] if generation > 0 and self._archive() else None
                reflection_1, reflection_2 = get_reflexion_prompt(previous)
                for name, instruction in (("proposed", None), ("reflected_1", reflection_1), ("reflected_2", reflection_2)):
                    if not any(stage["stage"] == name for stage in candidate["stages"]):
                        self._model_stage(candidate, name, instruction)
                self._evaluate_and_debug(candidate)
            self.state["next_generation"] = generation + 1
            self._save()
        return copy.deepcopy(self._archive())
