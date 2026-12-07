"""Real browser and SDK, with deterministic replies from a loopback HTTP fixture."""

import base64
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote
from unittest.mock import patch

from PIL import Image

from sage.agent import Limits, Trace, run
from sage.environments import BrowserEnvironment
from sage.opencua import OpenCUAClient


@unittest.skipUnless(os.environ.get("SAGE_TEST_CHROMIUM"),
                     "Set SAGE_TEST_CHROMIUM to a Chromium executable for browser integration")
class BrowserEpisodeTests(unittest.TestCase):
    def test_click_completion_and_review_over_http(self):
        requests = []
        replies = [
            "pyautogui.click(140, 84)",
            'computer.terminate(status="success", answer="Green")',
            '{"accept":true,"evidence":"The page background is green."}',
        ]

        class CompletionHandler(BaseHTTPRequestHandler):
            def do_POST(self):
                if self.path != "/v1/chat/completions" or len(requests) >= len(replies):
                    self.send_error(400)
                    return
                text = replies[len(requests)]
                requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                data = json.dumps({
                    "id": f"fixture-{len(requests)}", "object": "chat.completion", "created": 1,
                    "model": "fixture-opencua", "choices": [{
                        "index": 0, "finish_reason": "stop",
                        "message": {"role": "assistant", "content": text},
                    }],
                    "usage": {"prompt_tokens": 128, "completion_tokens": 16, "total_tokens": 144},
                }).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        html = """<!DOCTYPE html><style>body {background:white} button {
          position:absolute; top:55px; left:85px; width:110px; height:58px
        }</style><button onclick="document.body.style.background='lime';this.remove()">
        Turn green</button>"""
        with ThreadingHTTPServer(("127.0.0.1", 0), CompletionHandler) as server:
            stop = threading.Event()
            server.timeout = 0.2

            def serve():
                while not stop.is_set():
                    server.handle_request()

            worker = threading.Thread(target=serve, daemon=True)
            worker.start()
            try:
                with TemporaryDirectory() as scratch, patch.dict(os.environ, {"NO_PROXY": "127.0.0.1"}):
                    evidence = Path(scratch) / "episode"
                    client = OpenCUAClient(base_url=f"http://127.0.0.1:{server.server_port}/v1",
                                           model="fixture-opencua", api_key="local-fixture", timeout=5)
                    self.addCleanup(client.client.close)
                    with BrowserEnvironment("data:text/html," + quote(html), width=280, height=168,
                                            executable_path=os.environ["SAGE_TEST_CHROMIUM"]) as env:
                        result = run("Turn the background green.", env, client, limits=Limits(max_calls=3),
                                     trace=Trace(evidence), task_id="local-green")
                        with Image.open(BytesIO(env.observe())) as final:
                            self.assertEqual(final.convert("RGB").getpixel((5, 5)), (0, 255, 0))
                    self.assertEqual((result.status, result.answer, result.actions), ("verified", "Green", 1))
                    self.assertEqual((result.calls, result.tokens, result.incomplete_usage_calls), (3, 432, 0))
                    events = [json.loads(line) for line in (evidence / "events.jsonl").read_text().splitlines()]
                    self.assertEqual([e["role"] for e in events if e["event"] == "request"],
                                     ["solver", "solver", "verifier"])
                    self.assertEqual([e["action"] for e in events if e["event"] == "dispatch"],
                                     [{"kind": "click", "args": {"x": 140, "y": 84}}])
                    saved = json.loads((evidence / "result.json").read_text())
                    self.assertEqual((saved["status"], saved["tokens"], saved["score"]), ("verified", 432, None))
                    for event in (e for e in events if e["event"] == "observation"):
                        self.assertTrue((evidence / (event["frame"] + ".png")).is_file())
            finally:
                stop.set()
                worker.join(timeout=2)
                self.assertFalse(worker.is_alive(), "Loopback HTTP fixture did not stop")

        # Check what the model transport actually received on each round.
        pixels = []
        for payload in requests:
            self.assertEqual(payload["model"], "fixture-opencua")
            blocks = payload["messages"][-1]["content"]
            (url,) = [block["image_url"]["url"] for block in blocks if block["type"] == "image_url"]
            with Image.open(BytesIO(base64.b64decode(url.split(",", 1)[1]))) as frame:
                pixels.append(frame.convert("RGB").getpixel((5, 5)))
        self.assertEqual(pixels, [(255, 255, 255), (0, 255, 0), (0, 255, 0)])
