"""v14's process-isolated HTTP deadline idea, without search/model-policy dependencies."""
import json
import multiprocessing
import time
import urllib.error
import urllib.parse
import urllib.request


class ModelError(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _http_worker(send, endpoint, payload, key, timeout):
    try:
        request = urllib.request.Request(endpoint, data=json.dumps(payload).encode(),
                                         headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
        with urllib.request.build_opener(NoRedirect).open(request, timeout=timeout) as response:
            body = response.read(2_000_001)
        send.send(("ok", body) if len(body) <= 2_000_000 else ("error", "response_too_large"))
    except urllib.error.HTTPError as exc:
        # Provider bodies can contain sensitive material. Never log them by default.
        send.send(("http", exc.code))
    except Exception as exc:
        send.send(("error", type(exc).__name__))
    finally:
        send.close()


def request_with_deadline(endpoint, payload, key, seconds):
    ctx = multiprocessing.get_context("spawn")
    receiver, sender = ctx.Pipe(duplex=False)
    process = ctx.Process(target=_http_worker, args=(sender, endpoint, payload, key, seconds), daemon=True)
    until = time.monotonic() + seconds
    process.start()
    sender.close()
    try:
        if not receiver.poll(max(0, until - time.monotonic())):
            return ("error", "absolute_request_timeout")
        try:
            return receiver.recv()
        except EOFError:
            return ("error", "transport_worker_exited")
    finally:
        receiver.close()
        if process.is_alive():
            process.terminate()
        process.join(timeout=0.5)
        if process.is_alive():
            process.kill()
            process.join(timeout=0.5)


class APIClient:
    def __init__(self, base_url, model, api_key, config, transport=request_with_deadline):
        parsed = urllib.parse.urlsplit(base_url)
        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("API base URL must be HTTPS without embedded credentials/query")
        if not model.strip() or not api_key.strip() or any(ch.isspace() for ch in api_key):
            raise ValueError("Model and valid API key required")
        if model.startswith("REPLACE_"):
            raise ValueError("Replace the example model ID before starting")
        self.endpoint = base_url.rstrip("/") + "/chat/completions"
        self.model, self.key, self.config, self.transport = model, api_key, config, transport

    def complete(self, messages, deadline, recorder):
        payload = {"model": self.model, "messages": messages, "stream": False,
                   "response_format": {"type": "json_object"}, "temperature": self.config.temperature,
                   "max_tokens": self.config.max_tokens}
        for attempt in range(self.config.api_attempts):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ModelError("task_deadline")
            recorder.emit("api_start", attempt=attempt + 1, model=self.model)
            start = time.monotonic()
            kind, body = self.transport(self.endpoint, payload, self.key, min(remaining, self.config.request_seconds))
            if kind == "ok":
                try:
                    parsed = json.loads(body)
                    choices = parsed["choices"]
                    if not isinstance(choices, list) or len(choices) != 1:
                        raise ValueError("expected one choice")
                    choice = choices[0]
                    content = choice["message"]["content"]
                    usage = parsed.get("usage")
                    if not isinstance(content, str) or len(content) > 64000:
                        raise ValueError("invalid content")
                    recorder.emit("api_end", status="response", duration_seconds=time.monotonic() - start,
                                  usage=usage if isinstance(usage, dict) else None,
                                  returned_model=parsed.get("model"), finish_reason=choice.get("finish_reason"))
                    # An incomplete model decision is a visible format failure, never executed.
                    return {"content": content, "complete": choice.get("finish_reason") == "stop"}
                except (ValueError, TypeError, KeyError, IndexError):
                    recorder.emit("api_end", status="invalid_envelope", duration_seconds=time.monotonic() - start, usage=None)
                    raise ModelError("invalid_provider_response")
            recorder.emit("api_end", status=str(body), duration_seconds=time.monotonic() - start, usage=None)
            retryable = kind == "error" or kind == "http" and (body in {408, 429} or 500 <= body < 600)
            if not retryable or attempt + 1 == self.config.api_attempts:
                raise ModelError(f"provider_{body}")
            delay = min(2 ** attempt, max(0, deadline - time.monotonic()))
            time.sleep(delay)
        raise ModelError("transport_exhausted")
