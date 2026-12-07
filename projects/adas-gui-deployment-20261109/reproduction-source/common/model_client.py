"""Injected synchronous model transport with durable before-dispatch accounting.

There is deliberately no network provider here. Token reservations use a
conservative byte bound for the offline fixture and retain the reservation even
when usage is lower. Production image/token accounting needs a verified adapter.
"""
import copy
import hashlib
import json
import os
from pathlib import Path
import threading
import time
import uuid

from .budget import Budget


class ModelError(RuntimeError):
    pass


class ModelClient:
    def __init__(self, config=None, transport=None, ledger=None, budget=None):
        self.config = dict(config or {})
        self.transport = transport
        self.ledger = ledger if ledger is not None else []
        self.budget = budget if budget is not None else Budget({
            "model_requests": 1000, "tokens": 20_000_000, "cost_usd": 0,
        })
        self._lock = threading.RLock()
        self._ambiguous = False
        self.records = []
        if isinstance(self.ledger, (str, os.PathLike)):
            self.ledger = Path(self.ledger)
            if self.ledger.exists():
                try:
                    records = [json.loads(line) for line in self.ledger.read_text(encoding="utf-8").splitlines() if line.strip()]
                    self._check_records(records)
                    self.records = copy.deepcopy(records)
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    raise ModelError("invalid or unresolved model ledger") from exc
            self.ledger.parent.mkdir(parents=True, exist_ok=True)
        elif isinstance(self.ledger, list):
            self._check_records(self.ledger)
            self.records = copy.deepcopy(self.ledger)
        elif not callable(self.ledger):
            raise ValueError("ledger must be JSONL path, list, or record callback")

    def _check_records(self, records):
        states = {}
        for record in records:
            states[record["request_id"]] = record
        if any(record.get("status") == "pending" or record.get("outcome_unknown") for record in states.values()):
            raise ModelError("unresolved model request; automatic replay is refused")

    def _append(self, record):
        record = copy.deepcopy(record)
        if isinstance(self.ledger, Path):
            with self.ledger.open("a", encoding="utf-8", newline="\n") as stream:
                stream.write(json.dumps(record, ensure_ascii=True, allow_nan=False) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
        elif isinstance(self.ledger, list):
            self.ledger.append(record)
        else:
            self.ledger(record)
        self.records.append(copy.deepcopy(record))

    def complete(self, role, messages, images=None, response_schema=None, phase="optimization") -> dict:
        with self._lock:
            if self._ambiguous:
                raise ModelError("previous request outcome is unknown; automatic replay is refused")
            if not callable(self.transport):
                raise ModelError("no model transport configured; live requests are disabled")
            if not isinstance(role, str) or not isinstance(messages, list):
                raise ValueError("role must be a string and messages a list")
            if images is not None and (not isinstance(images, list) or not all(isinstance(x, str) for x in images)):
                raise ValueError("images must be a list of data URLs")
            if images and not all(image.startswith('data:image/') and ';base64,' in image for image in images):
                raise ValueError('images must contain encoded image data URLs, not filesystem paths')
            maximum = self.config.get("max_output_tokens", 256)
            if isinstance(maximum, bool) or not isinstance(maximum, int) or maximum <= 0:
                raise ValueError("max_output_tokens must be a positive finite integer")
            request = {"role": role, "messages": copy.deepcopy(messages),
                       "images": copy.deepcopy(images or []), "response_schema": copy.deepcopy(response_schema),
                       "phase": phase, "max_output_tokens": maximum,
                       "model": self.config.get("model_id", self.config.get("model", "offline-injected-fixture"))}
            encoded = json.dumps(request, ensure_ascii=False, allow_nan=False).encode("utf-8")
            reservation = len(encoded) + 4096 * len(request["images"]) + maximum
            cost_bound = self.config.get("max_cost_usd", 0)
            self.budget.consume_many({"model_requests": 1, "tokens": reservation, "cost_usd": cost_bound})
            record = {"request_id": uuid.uuid4().hex, "status": "pending", "role": role,
                      "phase": phase, "request_sha256": hashlib.sha256(encoded).hexdigest(),
                      "request": copy.deepcopy(request), "model": request["model"],
                      "reserved_tokens": reservation, "tokens": reservation,
                      "cost_usd": cost_bound, "cached_tokens": 0}
            self._append(record)  # Durable pending intent must precede transport.
            response_received = False
            started = time.monotonic()
            try:
                envelope = self.transport(request)
                response_received = True
                # Keep malformed bodies too, for auditable format failures.
                try:
                    record['raw_response'] = json.loads(json.dumps(envelope, allow_nan=False))
                except (ValueError, TypeError):
                    record['raw_response_type'] = type(envelope).__name__
                content = envelope
                if isinstance(envelope, dict) and "content" in envelope:
                    content = envelope["content"]
                    usage = envelope.get("usage", {})
                    input_tokens = usage.get("input_tokens", 0)
                    output_tokens = usage.get("output_tokens", 0)
                    cached = usage.get("cached_tokens", 0)
                    for amount in (input_tokens, output_tokens, cached):
                        Budget._number(amount)
                    if "usage" in envelope:
                        record.update(tokens=input_tokens + output_tokens,
                                      input_tokens=input_tokens, output_tokens=output_tokens, cached_tokens=cached)
                    cost = envelope.get("cost_usd", 0)
                    Budget._number(cost)
                    record["cost_usd"] = cost
                    if record["tokens"] > reservation or cost > cost_bound:
                        self._ambiguous = True
                        raise ModelError("transport exceeded its pre-dispatch reservation")
                if isinstance(content, str):
                    content = json.loads(content)
                if not isinstance(content, dict):
                    raise ModelError("model response must be a JSON object")
                # Prevent non-JSON objects from escaping an injected transport.
                content = json.loads(json.dumps(content, allow_nan=False))
            except Exception as exc:
                self._ambiguous = self._ambiguous or not response_received
                record.update(status="failed", outcome_unknown=self._ambiguous,
                              error=type(exc).__name__, elapsed_seconds=time.monotonic() - started)
                self._append(record)
                if isinstance(exc, ModelError):
                    raise
                raise ModelError("model request failed: " + type(exc).__name__) from exc
            record["status"] = "completed"
            record['response'] = copy.deepcopy(content)
            record['elapsed_seconds'] = time.monotonic() - started
            self._append(record)
            return content
