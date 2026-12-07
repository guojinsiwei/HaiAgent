"""Carry opaque TLS to the experiment's single provider through the local HTTPS proxy."""
import select
import socket
import socketserver
import subprocess
import threading
import time


def keep_forward():
    target = "/mnt/data3/surf3/gemini-gpt-3x5-20261114/relay-network/provider-proxy.sock"
    while True:
        subprocess.run(["ssh", "-NT", "-o", "BatchMode=yes", "-o", "ConnectTimeout=12",
                        "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=3",
                        "-o", "ExitOnForwardFailure=yes", "-o", "StreamLocalBindUnlink=yes",
                        "-R", target + ":127.0.0.1:18443", "surf3-new"])
        time.sleep(5)


class Tunnel(socketserver.BaseRequestHandler):
    def handle(self):
        with socket.create_connection(("127.0.0.1", 17891), timeout=12) as upstream:
            host = b"api-us.relaycore.cn:443"
            upstream.sendall(b"CONNECT " + host + b" HTTP/1.1\r\nHost: " + host + b"\r\n\r\n")
            header = b""
            while not header.endswith(b"\r\n\r\n"):
                block = upstream.recv(1)
                if not block or len(header) > 8192:
                    return
                header += block
            if header.split(b" ", 2)[1] != b"200":
                return
            # Use the request deadline while forwarding screenshot uploads after CONNECT.
            upstream.settimeout(180)
            self.request.settimeout(180)
            peers = {self.request: upstream, upstream: self.request}
            while True:
                ready, _, _ = select.select(list(peers), [], [], 240)
                if not ready:
                    return
                for source in ready:
                    data = source.recv(65536)
                    if not data:
                        return
                    peers[source].sendall(data)


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    request_queue_size = 128


if __name__ == "__main__":
    with Server(("127.0.0.1", 18443), Tunnel) as server:
        threading.Thread(target=keep_forward, daemon=True).start()
        server.serve_forever()
