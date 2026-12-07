"""Run one official OSWorld task using its own setup, VM and evaluator."""

from contextlib import closing
from hashlib import sha256
import json
import math
from numbers import Real
from pathlib import Path
from uuid import uuid4

from .agent import Trace, run
from .environments import OSWorldEnvironment


class _OSWorldTask(OSWorldEnvironment):
    """Reset inside the episode so setup failures produce ordinary run artifacts."""

    def __init__(self, desktop, task, seed):
        self._desktop = desktop
        self.task, self.seed = task, seed
        self.initialized = False

    def observe(self):
        if not self.initialized:
            observation = self._desktop.reset(task_config=self.task, seed=self.seed)
            super().__init__(self._desktop, observation)
            self.initialized = True
        return super().observe()


def _write_grade(trace, grade):
    tmp = trace.directory / "grade.tmp"
    tmp.write_text(json.dumps(grade, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    tmp.replace(trace.directory / "grade.json")


def run_osworld(desktop, task, model, *, trace, case_version, seed=0, split="test",
                limits=None, policy=None):
    """Borrow a DesktopEnv configured for computer_13; the caller closes it."""
    task_id, goal = task["id"], task["instruction"]
    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError("OSWorld task requires an id")
    if split != "test" and not case_version:
        raise ValueError("training and validation require an environment/model revision (--case-version)")
    if desktop.action_space != "computer_13":
        raise ValueError("Use a DesktopEnv configured with action_space='computer_13'")
    task_digest = sha256(json.dumps(task, sort_keys=True).encode()).hexdigest()
    identity = {"case_version": case_version, "task_sha256": task_digest, "seed": seed,
                "adapter_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
                "provider": getattr(desktop, "provider_name", None),
                "snapshot": getattr(desktop, "snapshot_name", None)}
    grade = {"run_id": trace.run_id, "task_id": task_id, "task_sha256": task_digest,
             "benchmark": "osworld", "environment": identity, "status": "running",
             "terminal_action": None, "score": None}
    _write_grade(trace, grade)
    result = run(goal, _OSWorldTask(desktop, task, seed), model, trace=trace, case_version=json.dumps(identity),
                 split=split, task_id=task_id, limits=limits, policy=policy)
    grade["episode_status"] = result.status
    terminal = "DONE" if result.status == "verified" else None
    if terminal or result.status in {"action_limit", "call_limit", "token_limit", "unverified"}:
        try:
            if terminal:
                _, _, done, _ = desktop.step(terminal)
                if not done:
                    raise ValueError(f"OSWorld did not acknowledge terminal action {terminal}")
                grade["terminal_action"] = terminal
            value = desktop.evaluate()
            if not isinstance(value, Real) or not math.isfinite(value) or not 0 <= value <= 1:
                raise ValueError("official evaluator did not return a score in [0, 1]")
            grade.update(status="graded", score=float(value))
        except Exception as exc:
            grade.update(status="evaluation_error", error=type(exc).__name__)
    else:
        grade["status"] = "episode_error"
    _write_grade(trace, grade)
    return grade


def _osworld(args):
    from desktop_env.desktop_env import DesktopEnv
    from .cli import _settings

    task = json.loads(args.task.read_text(encoding="utf-8-sig"))
    if args.split != "test" and not args.case_version:
        raise ValueError("training and validation require --case-version")
    policy, limits, client = _settings(args)
    dest = args.out or Path("runs") / uuid4().hex
    with client:
        trace = Trace(dest, save_frames=not args.no_save_frames)
        try:
            desktop = DesktopEnv(provider_name=args.provider, path_to_vm=args.path_to_vm,
                                 action_space="computer_13", headless=True,
                                 require_a11y_tree=False, require_terminal=False)
        except Exception as exc:
            grade = {"run_id": trace.run_id, "task_id": task["id"], "benchmark": "osworld",
                     "status": "startup_error", "score": None, "error": type(exc).__name__}
            _write_grade(trace, grade)
        else:
            with closing(desktop):
                grade = run_osworld(desktop, task, client, trace=trace, case_version=args.case_version,
                                    seed=args.seed, split=args.split, limits=limits, policy=policy)
    print(json.dumps({"directory": str(dest.resolve()), **grade}, ensure_ascii=False))
    return 0 if grade["status"] == "graded" else 1


def add_osworld_parser(commands):
    from .cli import _add_agent_options

    parser = commands.add_parser("osworld", help="run and officially grade one OSWorld task")
    _add_agent_options(parser)
    parser.add_argument("--task", type=Path, required=True, help="official OSWorld task JSON")
    parser.add_argument("--provider", default="vmware", help="OSWorld provider name")
    parser.add_argument("--path-to-vm", help="VM path or provider-specific image identifier")
    parser.add_argument("--seed", type=int, default=0)
    parser.set_defaults(command_fn=_osworld)
