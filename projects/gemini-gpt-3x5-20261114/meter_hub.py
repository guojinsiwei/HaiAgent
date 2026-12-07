"""Serve only assigned WZ7 episodes through the private SSH-forwarded socket."""
import fcntl
import hmac
import json
import os
from pathlib import Path
import socketserver
import subprocess
import sys
import threading
import time
from relay import MODELS, request

root = Path(__file__).resolve().parent
network = root / "relay-network"
assigned = {tuple(row) for row in json.loads((root / "wz7.json").read_text())["tasks"]}
health_locks = {f: threading.Lock() for f in MODELS}
health_until = {f: 0 for f in MODELS}
retry_at = {f: 0 for f in MODELS}


def healthy(family):
    with health_locks[family]:
        now = time.monotonic()
        if now < health_until[family]:
            return True
        if now < retry_at[family]:
            return False
        try:
            available = any(m["id"] == MODELS[family] for m in request(family, "/v1/models")["data"])
        except Exception:
            available = False
        if available:
            health_until[family] = time.monotonic() + 25
        else:
            retry_at[family] = time.monotonic() + 12
        return available


class Session(socketserver.StreamRequestHandler):
    rbufsize = 0

    def handle(self):
        self.connection.settimeout(12)
        hello = json.loads(self.rfile.readline(1024))
        if not hmac.compare_digest(hello["auth"], (network / "bridge-auth").read_text().strip()):
            return
        row = tuple(hello["key"])
        if row not in assigned:
            return
        family, bench, method, tid = row
        slug = ("webgames-" if bench == "webgames" else "") + tid.replace("/*", "-all")
        if (root / "STOP").exists():
            return
        if not healthy(family):
            self.wfile.write(b'{"ready":false}\n')
            return
        self.connection.settimeout(None)
        self.wfile.write(b'{"ready":true}\n')
        subprocess.run([sys.executable, "-Bu", str(root / "meter.py"), family, method, slug],
                       cwd=root, stdin=self.connection, stdout=self.connection)


class Hub(socketserver.ThreadingUnixStreamServer):
    request_queue_size = 128
    daemon_threads = True


if __name__ == "__main__":
    os.umask(0o077)
    lock = (network / "meter-hub.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    path = network / "meter-hub.sock"
    if path.is_socket():
        path.unlink()
    with Hub(str(path), Session) as server:
        server.serve_forever()
