"""Run the frozen VLAAGUI adapter with the matched desktop and SAGE billing."""
from hashlib import sha256
import json
import math
from pathlib import Path
import signal
import tempfile
from time import monotonic, time

MODEL = "glm-5.3-flash"
METHOD = "vlaa_gui"
BENCH = "osworld_verified"


class TransportFailure(BaseException):
    """Leave the native format retry path on an upstream transport failure."""


class MeteredClient:
    def __init__(self, sdk, meter, category, out, stopped):
        self.sdk, self.meter, self.category, self.out, self.stopped = sdk, meter, category, out, stopped
        self.calls = {}
        self.spent = None
        self.start = monotonic()
        self.failed = False
        self.transport_error = None

    def close(self):
        # The case owns the SDK and closes it once after the agent and VM.
        pass

    def record(self, event, **values):
        with (self.out / "events.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(dict(event=event, at=time(), **values)) + "\n")

    def complete(self, role, payload):
        from infra.runtime import RunStop
        if self.failed or self.stopped():
            raise TransportFailure("Meter is on hold")
        if len(self.calls) >= 150:
            raise RunStop("model request limit")
        if monotonic() - self.start >= 7200:
            raise RunStop("wall time limit")
        if payload.get("model") != MODEL:
            raise RuntimeError("Unexpected model in the frozen VLAAGUI payload")
        number = len(self.calls) + 1
        self.calls[number] = {"role": role}
        self.record("request", number=number, role=role)
        try:
            response = self.meter(self.sdk, role, self.category, **dict(payload, reasoning_effort="low"))
            choice = response.choices[0]
            text = choice.message.content
            if not isinstance(text, str) or not text.strip():
                raise ValueError("Empty model reply")
            self.record("reply", number=number, role=role)
            return text
        except Exception as exc:
            self.failed = True
            self.transport_error = type(exc).__name__
            raise TransportFailure(type(exc).__name__) from exc


def make_agent(native, task, out, client):
    from adapters.methods import MethodAgent
    from baseline_contract_guard import wrap

    keys = ("task_id", "method", "benchmark", "mode", "reasoning_effort", "max_steps", "max_requests",
            "max_seconds", "max_output_tokens", "coordinate_type", "platform", "history_type",
            "external_vlm_adapter", "visual_overlay", "visual_warnings", "semantic_completion_audit",
            "diagnostic_crops", "disable_step_limit", "bounded_response_recovery", "clock_start_at_first_request")
    native_cfg = native.model_config(BENCH, METHOD, task["id"], out)
    cfg = {key: native_cfg[key] for key in keys}
    cfg.update(solver_model=MODEL, role_model=MODEL)
    assert (cfg["max_steps"], cfg["max_requests"], cfg["max_seconds"], cfg["reasoning_effort"]) == (50, 150, 7200, "low")
    native.write(out / "run-config.json", cfg)
    return wrap(MethodAgent(cfg, out, client=client), BENCH, out)


def verify():
    stack = Path("/data/share/lizh639/gemini-gpt-3x5-20261114/gpt-osworld-verified-20261115")
    import sys
    sys.path.insert(0, str(stack))
    import fixed_verified
    return fixed_verified.load_native("vlaa-gui")


def preflight(native, task):
    def reject(*args, **kwargs):
        raise AssertionError("Preflight must not submit a model request")
    with tempfile.TemporaryDirectory(prefix="matched-vlaa-preflight-") as tmp:
        out = Path(tmp)
        client = MeteredClient(None, reject, "preflight", out, lambda: False)
        agent = make_agent(native, task, out, client)
        agent.close()
        assert not client.calls


def run_case(native, task, out, *, host, prepare, protect, stopped):
    from openai import OpenAI

    out.mkdir(parents=True, exist_ok=False)
    cfg = host.BASE_READ(host.BASE / "runtime.json")
    sdk = OpenAI(base_url=cfg["base_url"], api_key=Path(cfg["api_key_file"]).read_text().strip(),
                 max_retries=0, timeout=host.CONFIG["settings"]["request_timeout"])
    # Verified campaign import uses module-level callbacks. Only this process
    # sees the replacements and each process handles a single attempt.
    def environment(raw, directory):
        desktop = protect(prepare(host.wz7_env.create_desktop, raw, directory))
        return desktop, desktop.reset(task_config=raw, seed=0)

    def agent(bench, method, ident, directory):
        assert bench == BENCH and method == METHOD and ident == task["id"] and directory == out
        client = MeteredClient(sdk, host.parallel.metered, host.ROOT.name + "." + METHOD + ".project", out, stopped)
        return make_agent(native, task, out, client)

    def exact_task(bench, row):
        assert bench == BENCH and row["id"] == task["id"]
        return task

    def deadline(*_):
        raise TimeoutError("Matched OSWorld VLAAGUI deadline")

    native.task, native.os_environment, native.make_agent = exact_task, environment, agent
    native.stopped = stopped
    signal.signal(signal.SIGALRM, deadline)
    signal.alarm(7200 + 2100)
    try:
        native.run_os({"id": task["id"]}, METHOD, out)
        result = host.BASE_READ(out / "result.json")
        cleanup = not (out / "cleanup-error.json").exists() and host.wz7_env.verify_cleanup(out)
        score = result.get("official_score")
        official = (result.get("status") == "completed" and not result.get("error") and cleanup
                    and type(score) in (int, float) and math.isfinite(score) and 0 <= score <= 1)
        host.BASE_WRITE(out / "grade.json", dict(
            task_id=task["id"], task_sha256=sha256(json.dumps(task, sort_keys=True).encode()).hexdigest(),
            status="graded" if official else result["status"], score=score if official else None,
            episode_status=result.get("stop_reason"), cleaned=cleanup, wz7_cleanup_verified=cleanup))
    finally:
        signal.alarm(0)
        sdk.close()
