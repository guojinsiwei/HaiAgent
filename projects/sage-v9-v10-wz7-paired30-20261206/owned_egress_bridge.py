"""Temporary HTTP CONNECT bridge through the owned surf3 SSH SOCKS tunnel.

The service binds only to loopback. It is used only for OSWorld's Google-site
network preflight and the two matching recovery tasks.
"""

from http.server import BaseHTTPRequestHandler
from socketserver import ThreadingTCPServer
import os
import select
import socket


HTTP_PORT = int(os.environ.get("OWNED_BRIDGE_PORT", "17893"))
SOCKS_PORT = 17892
ALLOWED = ("google.com", "google.com.hk", "gstatic.com", "googleusercontent.com", "googleapis.com")
# surf3's DNS poisons these names. The address below was checked with curl's
# --resolve while retaining each original hostname and valid TLS certificate.
GOOGLE_DNS_FIX = {"www.google.com": "142.250.73.142", "www.google.com.hk": "142.250.73.142"}


def exact_read(sock, count):
    parts = bytearray()
    while len(parts) < count:
        chunk = sock.recv(count - len(parts))
        if not chunk:
            raise ConnectionError("SOCKS tunnel closed")
        parts.extend(chunk)
    return bytes(parts)


def connect_socks(host, port):
    upstream = socket.create_connection(("127.0.0.1", SOCKS_PORT), timeout=15)
    try:
        upstream.sendall(b"\x05\x01\x00")
        if exact_read(upstream, 2) != b"\x05\x00":
            raise ConnectionError("SOCKS authentication rejected")
        if host in GOOGLE_DNS_FIX:
            address = b"\x01" + socket.inet_aton(GOOGLE_DNS_FIX[host])
        else:
            name = host.encode("idna")
            if len(name) > 255:
                raise ValueError("Host too long")
            address = b"\x03" + bytes([len(name)]) + name
        upstream.sendall(b"\x05\x01\x00" + address + port.to_bytes(2, "big"))
        reply = exact_read(upstream, 4)
        if reply[:2] != b"\x05\x00":
            raise ConnectionError("SOCKS connection rejected")
        address_size = {1: 4, 4: 16}.get(reply[3])
        if reply[3] == 3:
            address_size = exact_read(upstream, 1)[0]
        if address_size is None:
            raise ConnectionError("Invalid SOCKS response")
        exact_read(upstream, address_size + 2)
        upstream.settimeout(None)
        return upstream
    except BaseException:
        upstream.close()
        raise


class Handler(BaseHTTPRequestHandler):
    def do_CONNECT(self):
        try:
            host, port_text = self.path.rsplit(":", 1)
            host = host.lower().rstrip(".")
            port = int(port_text)
            if port != 443 or not any(host == suffix or host.endswith("." + suffix) for suffix in ALLOWED):
                self.send_error(403)
                return
            upstream = connect_socks(host, port)
        except (ConnectionError, OSError, ValueError):
            self.send_error(502)
            return
        try:
            self.send_response(200, "Connection Established")
            self.end_headers()
            sockets = (self.connection, upstream)
            while True:
                readable, _, _ = select.select(sockets, [], [], 120)
                if not readable:
                    break
                for source in readable:
                    data = source.recv(65536)
                    if not data:
                        return
                    (upstream if source is self.connection else self.connection).sendall(data)
        except OSError:
            pass
        finally:
            upstream.close()

    def log_message(self, *_):
        pass


class Server(ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    with Server(("127.0.0.1", HTTP_PORT), Handler) as server:
        server.serve_forever()
