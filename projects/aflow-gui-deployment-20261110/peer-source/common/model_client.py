"""One broker-owned, metered model path for optimizer and workflow roles."""
import hashlib
import json
import os
import time
import urllib.request
import uuid
from .budget import UnknownRequest


class FormatError(ValueError):
    pass


class ModelClient:
    def __init__(self, config, budget, journal, fixture=None):
        self.config, self.budget, self.journal = config, budget, journal
        self.fixture = fixture
        self.totals = {}

    def call(self, role, messages, images=None, response_schema=None, phase="optimization", timeout=None):
        images = images or []
        request_id = str(uuid.uuid4())
        # Bytes bound text tokens conservatively; image bound is explicitly frozen per provider.
        input_bound = len(json.dumps(messages, ensure_ascii=False).encode("utf-8")) + 128
        input_bound += len(images) * self.config.get("image_token_bound", 20000)
        reserved = input_bound + self.config["max_output_tokens"]
        self.budget.reserve(request_id, reserved)
        start = time.monotonic()
        self.journal.emit("model_dispatched", request_id=request_id, role=role, phase=phase,
                          messages=messages, response_schema=response_schema,
                          images=[hashlib.sha256(x.encode()).hexdigest() for x in images])
        usage, cost = None, None
        try:
            if self.config["provider"] == "mock":
                if self.fixture is None:
                    raise ValueError("Explicit mock fixture required")
                content = self.fixture(role, messages, images)
                if not isinstance(content, str):
                    content = json.dumps(content)
                usage = dict(prompt_tokens=0, completion_tokens=0, cached_tokens=0)
                provider_id, cost = "mock-" + request_id, 0.0
            else:
                key = os.environ[self.config["api_key_env"]]
                wire_messages = [dict(x) for x in messages]
                if images:
                    content_items = [{"type": "text", "text": str(wire_messages[-1]["content"])}]
                    for image in images:
                        if not image.startswith("data:image/png;base64,"):
                            raise ValueError("Model images must contain real PNG data, not paths")
                        content_items.append({"type": "image_url", "image_url": {"url": image}})
                    wire_messages[-1]["content"] = content_items
                payload = dict(model=self.config["model"], messages=wire_messages,
                               max_tokens=self.config["max_output_tokens"], **self.config.get("parameters", {}))
                request = urllib.request.Request(self.config["base_url"].rstrip("/") + "/chat/completions",
                    data=json.dumps(payload).encode(), headers={"Authorization": "Bearer " + key,
                    "Content-Type": "application/json", "X-Client-Request-Id": request_id})
                with urllib.request.urlopen(request, timeout=min(timeout or 120, self.config.get("timeout", 120))) as response:
                    result = json.load(response)
                content = result["choices"][0]["message"]["content"]
                native_usage = result["usage"]
                usage = dict(prompt_tokens=int(native_usage["prompt_tokens"]),
                    completion_tokens=int(native_usage["completion_tokens"]),
                    cached_tokens=int(native_usage.get("prompt_tokens_details", {}).get("cached_tokens", 0)))
                provider_id = result.get("id", "")
                rates = self.config["usd_per_million_tokens"]
                cost = ((usage["prompt_tokens"] - usage["cached_tokens"]) * rates["input"]
                    + usage["cached_tokens"] * rates["cached"] + usage["completion_tokens"] * rates["output"]) / 1e6
            self.budget.settle(request_id, usage["prompt_tokens"] + usage["completion_tokens"])
        except BaseException as exc:
            self.budget.unknown(request_id)
            # Do not log exception strings that could include a provider URL, header, or credentials.
            self.journal.emit("model_outcome", request_id=request_id, role=role, phase=phase,
                status="usage_bound_violation" if usage is not None else "unknown", usage=usage,
                actual_usd=cost, elapsed=time.monotonic()-start)
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            raise UnknownRequest("Model outcome/usage unknown; no automatic resend") from None
        self.journal.emit("model_outcome", request_id=request_id, provider_request_id=provider_id,
            role=role, phase=phase, status="ok", response=content, usage=usage,
            actual_usd=cost, simulated=self.config["provider"] == "mock", elapsed=time.monotonic()-start)
        total = self.totals.setdefault(phase, dict(calls=0, tokens=0, actual_usd=0.0))
        total["calls"] += 1
        total["tokens"] += usage["prompt_tokens"] + usage["completion_tokens"]
        total["actual_usd"] += cost
        return content


def parse_json_response(content):
    try:
        value = json.loads(content)
        if not isinstance(value, dict):
            raise ValueError()
        return value
    except (ValueError, TypeError):
        raise FormatError("Expected a JSON object; this model call remains charged") from None
