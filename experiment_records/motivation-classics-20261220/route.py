"""One verified RelayCore TLS socket per call. No API credentials or POSTs here."""

import copy
import http.client
import ipaddress
import json
import socket
import ssl
import threading
import time
from contextlib import closing
from datetime import datetime, timezone

HOST = "api-cn.relaycore.cn"
PATH = "/v1/chat/completions"
ENDPOINT = "https://" + HOST + PATH
LONDON_PIN = "86.53.207.207"
GUANGDONG = frozenset({"Guangzhou", "Shenzhen", "Zhuhai", "Dongguan", "Foshan"})
TTL = 20 * 60
_lock = threading.Lock()
_peer = None
_origins = None
_expires = 0.0
_proofs = {}


class RouteError(OSError):
    """Stop this request. Never switch to a different peer on a dial failure."""


def _utc():
    return datetime.now(timezone.utc).isoformat()


def _geo(host, path):
    # No environment proxies or automatic redirects. Only the public IP is sent.
    with closing(http.client.HTTPSConnection(host, timeout=12)) as c:
        c.request("GET", path, headers={"Connection": "close"})
        with c.getresponse() as r:
            if r.status != 200:
                raise RouteError(f"Location source {host} returned HTTP {r.status}")
            data = r.read(32769)
    if len(data) > 32768:
        raise RouteError("Oversized location response")
    result = json.loads(data)
    if not isinstance(result, dict) or result.get("success") is False:
        raise RouteError("Missing location data")
    return result


def _attest(ip):
    if not ipaddress.IPv4Address(ip).is_global:
        raise RouteError("Nonpublic peer")
    origins = []
    for host, path in (("ipinfo.io", f"/{ip}/json"), ("ipwho.is", f"/{ip}")):
        data = _geo(host, path)
        country = data.get("country_code") or data.get("country")
        city, region = data.get("city"), data.get("region")
        if data.get("ip") != ip or not isinstance(city, str):
            raise RouteError("Missing or mismatched peer attribution")
        origins.append(dict(source=f"https://{host}{path}", ip=ip, country=country,
                            city=city, region=region))
    if ip == LONDON_PIN:
        allowed = all((o["country"], o["city"]) == ("GB", "London") for o in origins)
    else:
        allowed = all(o["country"] == "CN" and o["city"] in GUANGDONG and
                      o["region"] in ("Guangdong", "Guangdong Province") for o in origins)
    if not allowed:
        raise RouteError("Peer outside the approved locations")
    return origins


def _initial_peer():
    # DNS only discovers Guangdong candidates. Do not connect to any candidate
    # before both independent checks. The sole permitted UK address is fixed.
    try:
        answers = socket.getaddrinfo(HOST, 443, socket.AF_INET, socket.SOCK_STREAM)
    except OSError:
        answers = []
    for ip in sorted({answer[4][0] for answer in answers} - {LONDON_PIN}):
        try:
            return ip, _attest(ip)
        except (OSError, ValueError, http.client.HTTPException):
            continue
    return LONDON_PIN, _attest(LONDON_PIN)


class _OneRequest(http.client.HTTPSConnection):
    auto_open = False

    def __init__(self, tls, path, expires):
        super().__init__(HOST, timeout=355)
        self.sock = tls
        self._allowed_path = path
        self._deadline = expires
        self._used = False

    def connect(self):
        raise RouteError("Reconnection disabled. Obtain a new verified connection.")

    def putrequest(self, method, url, **kwargs):
        if (self._used or self.sock is None or url != self._allowed_path
                or method not in ("HEAD", "POST") or time.monotonic() >= self._deadline):
            raise RouteError("Expired, reused or misdirected request")
        self._used = True
        super().putrequest(method, url, **kwargs)

    def getresponse(self):
        response = super().getresponse()
        if 300 <= response.status < 400:
            response.close()
            self.close()
            raise RouteError("RelayCore redirect refused")
        return response


def _dial(ip, path, expires):
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as raw:
        raw.settimeout(12)
        if hasattr(socket, "TCP_MAXSEG"):
            raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_MAXSEG, 1100)
        raw.connect((ip, 443))
        tls = context.wrap_socket(raw, server_hostname=HOST)
    try:
        if tls.getpeername() != (ip, 443) or time.monotonic() >= expires:
            raise RouteError("Wrong or expired TLS peer")
        tls.settimeout(355)
        return _OneRequest(tls, path, expires)
    except BaseException:
        tls.close()
        raise


def _verify(path):
    global _peer, _origins, _expires
    with _lock:
        now = time.monotonic()
        if now >= _expires:
            # The first successful selection pins the process for its lifetime.
            # Revalidate that address after 20 minutes even if DNS has changed.
            if _peer is None:
                _peer, _origins = _initial_peer()
            else:
                _origins = _attest(_peer)
            _expires = now + TTL
            _proofs.clear()
        if path not in _proofs:
            with closing(_dial(_peer, path, _expires)) as probe:
                probe.sock.settimeout(12)
                probe.request("HEAD", path, headers={"Connection": "close"})
                with probe.getresponse() as response:
                    status = response.status
                # Unsupported HEAD (404/405) proves transport only.
                if not 200 <= status < 500 or status in (408, 429):
                    raise RouteError(f"Unavailable ingress HTTP {status}")
            _proofs[path] = dict(utc=_utc(), endpoint="https://" + HOST + path,
                                 host=HOST, peer=_peer, http_head=status,
                                 fallback=False, origins=_origins)
        return copy.deepcopy(_proofs[path]), _expires


def connect(path=PATH):
    """Return (connected HTTPSConnection, proof). Caller owns and closes it."""
    if path not in (PATH, "/v1/messages"):
        raise RouteError("Unapproved RelayCore path")
    proof, expires = _verify(path)
    conn = _dial(proof["peer"], path, expires)
    proof.update(tls=conn.sock.version(), connected_utc=_utc())
    return conn, proof


if __name__ == "__main__":
    # No model POST. Check the separate authenticated TLS socket, then close it.
    connection, receipt = connect()
    connection.close()
    print(json.dumps(receipt, sort_keys=True))
