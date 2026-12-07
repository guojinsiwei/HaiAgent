"""Process-local bridge to the installed OSWorld infrastructure, never to SAGE.

The caller owns worker processes and task/model configuration. This bridge reuses
the pinned CPU VM factory, public fixture cache and shared resource leases. Each
instance gets a new VM and evaluation cache; official grading remains private.
"""
from contextlib import contextmanager
import hashlib
import importlib
import json
import math
from numbers import Real
import os
from pathlib import Path
import signal
import sys
import threading
import time


def _write(path, value):
    target = Path(path)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(target)


def _module(name, root):
    """Fail on a conflicting already-loaded module instead of changing its identity."""
    module = importlib.import_module(name)
    if Path(module.__file__).resolve().parent != root:
        raise RuntimeError(f"Unexpected infrastructure module: {name}")
    return module


@contextmanager
def _deadline(seconds):
    if threading.current_thread() is not threading.main_thread():
        raise RuntimeError("OSWorld grading requires a dedicated worker main thread")
    if signal.getitimer(signal.ITIMER_REAL)[0]:
        raise RuntimeError("An evaluator deadline cannot replace an existing timer")
    previous = signal.getsignal(signal.SIGALRM)
    class Expired(BaseException):
        pass
    def alarm(*_):
        raise Expired()
    signal.signal(signal.SIGALRM, alarm)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    except Expired:
        raise TimeoutError("Official OSWorld evaluation deadline exceeded") from None
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


class NativeDesktop:
    """One fresh official DesktopEnv; use one instance per worker process.

    ``step`` accepts the official computer_13 dictionaries. The external QEMU
    fallback accepts Python strings only, so dispatch calls DesktopEnv.step
    directly. No model-generated Python is accepted by this interface.
    """
    def __init__(self, task, out, config, stop=lambda: False):
        self.out = Path(out).resolve()
        self.out.mkdir(parents=True, exist_ok=True)
        self.env = None
        self.pool = None
        self.cleaned = False
        self.observation = None
        self.stop = stop
        self.owner = config.get("owner", "lizh639")
        self.key = f"HLD_GUI:{self.out}:{os.getpid()}"
        self._cwd = Path.cwd()
        if config.get("environment_seed", 0) != 0:
            raise ValueError("This pinned environment supports seed 0 only")
        if (self.out / "container-intent.json").exists():
            raise FileExistsError("A prior environment attempt exists; use a new run directory")
        pins = config["source_pins"]
        if not pins:
            raise ValueError("Infrastructure source pins are required")
        for filename, expected in pins.items():
            if hashlib.sha256(Path(filename).read_bytes()).hexdigest() != expected:
                raise RuntimeError(f"Infrastructure source changed: {filename}")
        environment_root = Path(config["environment_root"]).resolve()
        pool_root = Path(config["pool_root"]).resolve()
        required = [environment_root / name for name in (
            "environment.py", "runtime_guard.py", "cache_assets.py", "grading_cache.py")]
        required.append(pool_root / "shared_pool.py")
        if any(str(path) not in pins for path in required):
            raise ValueError("Source pins omit a required infrastructure dependency")
        sys.path[:0] = [str(environment_root), str(pool_root)]
        os.environ.update(FIXED_BASELINE_CASE_DIR=str(self.out), CUDA_VISIBLE_DEVICES="",
                          NVIDIA_VISIBLE_DEVICES="void", PYTHONDONTWRITEBYTECODE="1")
        self.pool = _module("shared_pool", pool_root)
        factory = _module("environment", environment_root)
        assets = _module("cache_assets", environment_root)
        cache = _module("grading_cache", environment_root)
        try:
            _write(self.out / "environment-status.json", dict(phase="admission", pid=os.getpid()))
            until = time.monotonic() + config.get("admission_seconds", 1800)
            while self.pool.request("osworld_verified", "HLD_GUI", self.key) is None:
                if self.stop():
                    raise RuntimeError("user_stop")
                if time.monotonic() >= until:
                    raise TimeoutError("Shared OSWorld execution admission timed out")
                time.sleep(1)
            self.pool.bind("osworld_verified", self.key, os.getpid())
            if self.stop():
                raise RuntimeError("user_stop")
            _write(self.out / "environment-status.json", dict(phase="fixtures", pid=os.getpid()))
            assets.prefetch(task)
            directory = cache.prepare_cache(environment_root / "assets",
                                            self.out / "evaluation-cache", task["id"])
            with self.pool.cold_slot("osworld_verified", "HLD_GUI", self.stop):
                _write(self.out / "environment-status.json", dict(phase="native_setup", pid=os.getpid()))
                self.env = factory.make_environment(directory)
                container = self.env.provider.container
                _write(self.out / "container.json", dict(id=container.id, name=container.name,
                       pid=os.getpid(), task_id=task["id"], experiment="HLD_GUI"))
                self.env.action_space = "computer_13"
                # Mutation requests must not be silently retried by the controller.
                self.env.controller.retry_times = 1
                self.observation = self.env.reset(task_config=task, seed=0)
                self.env.controller.retry_times = 1  # reset may replace the controller
                self.env.action_space = "computer_13"
            self._validate_observation(self.observation)
            (self.out / "initial.png").write_bytes(self.observation["screenshot"])
            _write(self.out / "environment-status.json", dict(phase="ready", pid=os.getpid(),
                   action_space="computer_13", native_step=True))
        except BaseException:
            self.close()
            raise

    @staticmethod
    def _validate_observation(observation):
        if (not isinstance(observation, dict) or
                not isinstance(observation.get("screenshot"), bytes) or
                not observation["screenshot"].startswith(b"\x89PNG\r\n\x1a\n")):
            raise RuntimeError("Official observation has no complete PNG header")

    def step(self, action):
        if self.cleaned or self.env is None:
            raise RuntimeError("Desktop is closed")
        if self.stop():
            raise RuntimeError("user_stop")
        if type(action) is not dict or type(action.get("action_type")) is not str:
            raise ValueError("An official structured GUI action is required")
        # The host validates each action's parameters before this boundary.
        original = self.env.controller.execute_python_command
        def checked(command):
            receipt = original(command)
            if not isinstance(receipt, dict) or receipt.get("returncode") != 0:
                raise RuntimeError("GUI command outcome failed or is unknown; no replay")
            return receipt
        self.env.controller.execute_python_command = checked
        try:
            self.observation, _, _, _ = type(self.env).step(self.env, action, pause=.5)
        finally:
            self.env.controller.execute_python_command = original
        self._validate_observation(self.observation)
        return self.observation

    def refresh(self):
        if self.cleaned or self.env is None:
            raise RuntimeError("Desktop is closed")
        self.observation = self.env._get_obs()
        self._validate_observation(self.observation)
        return self.observation

    observe = refresh

    def score(self, seconds=600):
        if self.cleaned or self.env is None:
            raise RuntimeError("Desktop is closed")
        with _deadline(seconds):
            score = self.env.evaluate()
        # Official metrics such as compare_audios return numpy real scalars.
        # Preserve their value; reject strings, arrays and nonfinite/out-of-range
        # results instead of requiring the exact builtin int/float class.
        native_type = type(score).__module__ + "." + type(score).__name__
        if isinstance(score, bool) or not isinstance(score, Real):
            raise RuntimeError("Official evaluator returned a non-real score: " + native_type)
        score = float(score)
        if not math.isfinite(score) or not 0 <= score <= 1:
            raise RuntimeError(f"Official evaluator returned an invalid score: {score!r} ({native_type})")
        _write(self.out / "official-score.json", dict(native_type=native_type, score=score))
        return score

    def close(self):
        if self.cleaned:
            return
        errors = []
        try:
            if self.env is not None:
                try:
                    self.env.close()
                except BaseException as exc:
                    errors.append(f"native_close:{type(exc).__name__}")
            self._reconcile_container()
            self.cleaned = True
        except BaseException as exc:
            errors.append(f"reconcile:{type(exc).__name__}")
            raise
        finally:
            os.chdir(self._cwd)
            if self.pool is not None and self.cleaned:
                self.pool.release("osworld_verified", self.key)
            _write(self.out / "cleanup.json", dict(cleaned=self.cleaned, errors=errors,
                   pid=os.getpid(), at=time.time()))
            if not self.cleaned:
                _write(self.out / "ENVIRONMENT-HOLD.json", dict(key=self.key, pid=os.getpid(),
                       reason="Native cleanup was not verified; no new trial may be admitted"))

    def _reconcile_container(self):
        """Inspect only this worker's recorded name, including partial setup failures."""
        intent = self.out / "container-intent.json"
        if not intent.exists():
            if self.env is not None:
                raise RuntimeError("Missing native container creation receipt")
            return
        record = json.loads(intent.read_text())
        if record.get("pid") != os.getpid():
            raise RuntimeError("Container creation receipt belongs to another worker")
        import docker
        client = docker.from_env()
        try:
            try:
                container = client.containers.get(record["name"])
            except docker.errors.NotFound:
                return
            labels = container.attrs["Config"].get("Labels", {})
            if container.name != record["name"] or labels.get("owner") != self.owner:
                raise RuntimeError("Native container ownership differs")
            container.stop(timeout=30)
            container.remove(v=True)
            try:
                client.containers.get(record["name"])
            except docker.errors.NotFound:
                return
            raise RuntimeError("Owned OSWorld container remains after cleanup")
        finally:
            client.close()
