"""Model admission, request accounting and response audit, independent of the role graph."""
from dataclasses import asdict
from hashlib import sha256
from time import monotonic
from .interfaces import DeadlineAware, Model


class Halt(Exception):
    def __init__(self, status, detail):
        self.status, self.detail = status, detail


class Session:
    def __init__(self, model: Model, settings, result, log):
        self.model, self.settings, self.result, self.log = model, settings, result, log
        self.deadline = monotonic() + settings.seconds
        if isinstance(model, DeadlineAware):
            model.set_deadline(self.deadline)

    def request(self, role, state, images):
        if role != "repair" and self.result.project_calls >= self.settings.max_calls:
            raise Halt("call_limit", "project model call limit reached")
        if monotonic() >= self.deadline:
            raise Halt("time_limit", "episode deadline reached")
        self.result.calls += 1
        if role == "repair":
            self.result.repair_calls += 1
        self.result.role_calls[role] = self.result.role_calls.get(role, 0) + 1
        self.log("request", number=self.result.calls, role=role, state=state,
                 frames=[sha256(png).hexdigest() for _, png in images], max_tokens=self.settings.max_tokens)
        try:
            reply = self.model.complete(role, state, images)
        except Exception as exc:
            self.result.unknown_usage += 1
            if role == "repair":
                self.result.repair_unknown_usage += 1
            chain = []
            cause = exc
            while cause is not None and len(chain) < 5:
                chain.append(type(cause).__name__)
                cause = cause.__cause__ or cause.__context__
            # Types only: never persist request headers, credentials or URLs.
            self.log("model_error", role=role, number=self.result.calls,
                     exception_chain=chain, usage_unknown=True, retried=False)
            raise Halt("model_error", f"{role}: {type(exc).__name__}") from exc
        if reply.input_tokens is None or reply.output_tokens is None:
            self.result.unknown_usage += 1
            if role == "repair":
                self.result.repair_unknown_usage += 1
        self.result.input_tokens += reply.input_tokens or 0
        self.result.output_tokens += reply.output_tokens or 0
        if role == "repair":
            self.result.repair_input_tokens += reply.input_tokens or 0
            self.result.repair_output_tokens += reply.output_tokens or 0
        self.log("reply", number=self.result.calls, role=role, **asdict(reply))
        return reply.text if reply.finish == "stop" else ""
