"""Forward one trial's DeepSeek requests; keep the shared credential on the host."""

import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import stat
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

MODEL = "deepseek-flash"
URL = "https://api.relaycore.cn/v1/chat/completions"
SECRET = Path.home() / ".config/hld-benchmark-credentials/relaycore-dpsk-236-20261205.key"
LIMIT = 50_000_000
MAX_OUTPUT = 16_384


def llm_key():
    metadata = SECRET.lstat()
    if (not stat.S_ISREG(metadata.st_mode) or stat.S_IMODE(metadata.st_mode) != 0o600
            or metadata.st_uid != os.getuid()):
        raise RuntimeError("RelayCore credential permissions differ from the experiment config")
    token = SECRET.read_text().strip()
    if not token.startswith("sk-") or len(token.split()) != 1:
        raise RuntimeError("Invalid RelayCore credential file")
    return token


class Gateway(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def fail(self, code, message):
        payload = json.dumps({"error": {"message": message}}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self.fail(404, "Unknown route")
            return
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 512_000:
                raise ValueError("Invalid model request size")
            raw = self.rfile.read(size)
            body = json.loads(raw)
            if body["model"] != MODEL or body["stream"] is not True:
                raise ValueError("Unexpected model or transport")
            output = min(int(body.get("max_tokens") or MAX_OUTPUT), MAX_OUTPUT)
            if output <= 0:
                raise ValueError("Invalid output ceiling")
            body["max_tokens"] = output
        except (TypeError, ValueError, KeyError):
            self.fail(400, "Invalid paired study model request")
            return
        # Use the recorded conservative rates, CNY per million tokens (micro-CNY/token).
        # UTF-8 length bounds text tokenization. Include protocol overhead per message.
        reserve = 2 * (len(raw) + 128 * len(body.get("messages", [])) + 1024) + 8 * output
        with self.server.lock:
            if self.server.charged + reserve > LIMIT:
                self.fail(402, "The per-trial 50 CNY reservation budget is exhausted")
                return
            self.server.charged += reserve
            self.server.sequence += 1
            serial = self.server.sequence
            self.server.record(dict(request=serial, kind="reserved", microcny=reserve))

        request = Request(URL, data=json.dumps(body).encode(), headers={
            "Authorization": "Bearer " + self.server.key, "Content-Type": "application/json",
            "Accept": "text/event-stream",
        })
        usage, done, status = None, False, None
        try:
            with urlopen(request, timeout=150) as upstream:
                status = upstream.status
                if "text/event-stream" not in upstream.headers.get("Content-Type", ""):
                    self.fail(502, "Unexpected RelayCore response type")
                    return
                self.send_response(status)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for line in upstream:
                    if line.startswith(b"data:"):
                        value = line[5:].strip()
                        if value == b"[DONE]":
                            done = True
                        else:
                            try:
                                usage = json.loads(value).get("usage") or usage
                            except (ValueError, AttributeError):
                                pass
                    self.wfile.write(line)
                    self.wfile.flush()
        except HTTPError as error:
            status = error.code
            self.fail(status, f"RelayCore HTTP {status}")
        except OSError:
            if status is None:
                self.fail(502, "RelayCore transport interrupted")
        finally:
            debited = reserve
            if isinstance(usage, dict):
                prompt, completion = usage.get("prompt_tokens"), usage.get("completion_tokens")
                if all(type(value) is int and value >= 0 for value in (prompt, completion)):
                    debited = 2 * prompt + 8 * completion
            # Unknown usage retains the full reservation. An HTTP refusal can
            # leave an unknown upstream charge and remains visible in the log.
            with self.server.lock:
                self.server.charged += debited - reserve
                self.server.record(dict(request=serial, kind="settled", status=status, done=done,
                                        usage=usage, microcny=debited))


@contextlib.contextmanager
def gateway(log):
    with ThreadingHTTPServer(("127.0.0.1", 0), Gateway) as server:
        server.key = llm_key()
        server.lock = threading.Lock()
        server.charged = 0
        server.sequence = 0

        def record(row):
            with log.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row) + "\n")
                stream.flush()
                os.fsync(stream.fileno())

        server.record = record
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()
