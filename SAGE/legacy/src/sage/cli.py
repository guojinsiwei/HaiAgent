"""Browser execution and offline, paired policy selection."""
import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

from .agent import Limits, Trace, run
from .environments import BrowserEnvironment
from .learning import Policy, Trial, propose, register
from .opencua import DEFAULT_IMAGE_PIXELS, OpenCUAClient


def _emit(data):
    print(json.dumps(data, ensure_ascii=False, allow_nan=False))


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def _trials(path):
    rows = Path(path).read_text(encoding="utf-8-sig").splitlines()
    return [Trial.from_dict(json.loads(line)) for line in rows if line.strip()]


def _settings(args):
    policy = Policy.load(args.policy) if args.policy else Policy()
    limits = Limits(max_actions=args.max_actions, max_calls=args.max_calls,
                    stop_at_tokens=args.stop_at_tokens, solver_tokens=args.solver_tokens,
                    review_tokens=args.review_tokens)
    client = OpenCUAClient(base_url=args.base_url, model=args.model,
                           api_key=os.getenv("SAGE_API_KEY") or "EMPTY",
                           max_image_pixels=args.max_image_pixels)
    return policy, limits, client


def _browser(args):
    dest = args.out or Path("runs") / uuid4().hex
    if args.split != "test" and not (args.task_id and args.case_version):
        raise ValueError("training/validation runs need --task-id and --case-version (fixture and model revision)")
    policy, limits, client = _settings(args)
    with client:
        trace = Trace(dest, save_frames=not args.no_save_frames)
        try:
            browser = BrowserEnvironment(args.url, headless=not args.show, executable_path=args.browser_executable)
        except Exception as exc:
            failure = {"run_id": trace.run_id, "task_id": args.task_id, "status": "startup_error",
                       "detail": str(exc)[:380], "calls": 0, "tokens": 0, "score": None}
            trace.event("startup_error", error=type(exc).__name__)
            trace.finish(failure)
            _emit({"directory": str(dest.resolve()), **failure})
            return 1
        identity = None
        if args.case_version:
            identity = json.dumps([args.case_version, args.url, args.base_url, args.browser_executable, args.show])
        with browser:
            result = run(args.goal, browser, client, trace=trace, limits=limits, policy=policy,
                         task_id=args.task_id, split=args.split, case_version=identity)
    _emit({"directory": str(dest.resolve()), **asdict(result), "tokens": result.tokens})
    return 0 if result.status == "verified" else 1


def _trial(args):
    record = _read(args.run / "result.json")
    grade = _read(args.grade)
    if not grade.get("run_id") or grade["run_id"] != record["run_id"] or grade["task_id"] != record["task_id"]:
        raise ValueError("the benchmark grade belongs to a different run or task")
    trial = Trial.from_dict({**record, "score": grade["score"]})
    _emit(asdict(trial))
    return 0


def _learn(args):
    parent = Policy.load(args.policy) if args.policy else Policy()
    proposal = propose(parent, _trials(args.train))
    if proposal is None:
        _emit({"proposal": None, "reason": "no supporting training evidence"})
        return 1
    if args.command == "propose":
        _emit(proposal.to_dict())
        return 0
    review = register(proposal, _trials(args.parent_runs), _trials(args.candidate_runs), args.out)
    _emit(asdict(review))
    return 0 if review.approved else 1


def _add_agent_options(parser):
    parser.add_argument("--base-url", default=os.getenv("SAGE_BASE_URL", "http://127.0.0.1:8000/v1"))
    parser.add_argument("--model", default=os.getenv("SAGE_MODEL", "opencua-7b"))
    parser.add_argument("--no-save-frames", action="store_true")
    parser.add_argument("--max-image-pixels", type=int, default=DEFAULT_IMAGE_PIXELS)
    defaults = Limits()
    for flag in ("max_actions", "max_calls", "solver_tokens", "review_tokens", "stop_at_tokens"):
        parser.add_argument("--" + flag.replace("_", "-"), type=int, default=getattr(defaults, flag))
    parser.add_argument("--out", type=Path)
    parser.add_argument("--policy", type=Path)
    parser.add_argument("--case-version", help="fixture, initial state/seed, browser and model revision")
    parser.add_argument("--split", choices=("train", "validation", "test"), default="test")


def main(argv=None):
    from .benchmark import add_osworld_parser

    parser = argparse.ArgumentParser(prog="sage")
    commands = parser.add_subparsers(dest="command", required=True)
    add_osworld_parser(commands)
    browser = commands.add_parser("run", help="solve a task in a fresh Chromium context")
    _add_agent_options(browser)
    browser.add_argument("--url", required=True)
    browser.add_argument("--goal", required=True)
    browser.add_argument("--task-id")
    browser.add_argument("--browser-executable")
    browser.add_argument("--show", action="store_true")
    browser.set_defaults(command_fn=_browser)

    trial = commands.add_parser("trial", help="join a benchmark grade to the exact run")
    trial.add_argument("--run", required=True, type=Path)
    trial.add_argument("--grade", required=True, type=Path)
    trial.set_defaults(command_fn=_trial)
    for name, helptext in (("propose", "derive a candidate from training runs"),
                           ("promote", "review paired validation runs and register a policy")):
        cmd = commands.add_parser(name, help=helptext)
        cmd.add_argument("--train", required=True, type=Path, help="training trials, JSONL")
        cmd.add_argument("--policy", type=Path, help="parent policy (default: built-in policy)")
        if name == "promote":
            cmd.add_argument("--parent-runs", required=True, type=Path)
            cmd.add_argument("--candidate-runs", required=True, type=Path)
            cmd.add_argument("--out", required=True, type=Path)
        cmd.set_defaults(command_fn=_learn)
    args = parser.parse_args(argv)
    try:
        return args.command_fn(args)
    except (ValueError, KeyError, OSError, ImportError) as exc:
        print(f"sage: {exc}", file=sys.stderr)
        return 2
