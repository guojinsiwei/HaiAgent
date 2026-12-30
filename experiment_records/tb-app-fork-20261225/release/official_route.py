"""Verified direct DeepSeek route for this temperature batch. Never selects a fallback."""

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

HOST = "api.deepseek.com"
PATH = "/v1/chat/completions"
ENDPOINT = "https://" + HOST + PATH
PIN = "offline-peer-8.invalid"
DNS_HOST = "dns.alidns.com"
SUBNET = "offline-peer-6.invalid/16"  # Public Guangdong subnet hint, not a user address.
DNS_PATH = f"/resolve?name={HOST}&type=A&edns_client_subnet={SUBNET}"
GUANGDONG = frozenset({"Guangzhou", "Shenzhen", "Zhuhai", "Dongguan", "Foshan"})
TTL = 20 * 60
_lock = threading.Lock()
_expires = 0.0
_proof = None


class RouteError(OSError):
    """Stop this request. Never switch to a different peer on a dial failure."""


def _utc():
    return datetime.now(timezone.utc).isoformat()


def _public_json(host, path):
    # No environment proxies, redirects, credentials, or task data on proof requests.
    with closing(http.client.HTTPSConnection(host, timeout=12)) as c:
        c.request("GET", path, headers={"Connection": "close"})
        with c.getresponse() as r:
            if r.status != 200:
                raise RouteError(f"Proof source {host} returned HTTP {r.status}")
            data = r.read(32769)
    if len(data) > 32768:
        raise RouteError("Oversized proof response")
    result = json.loads(data)
    if not isinstance(result, dict) or result.get("success") is False:
        raise RouteError("Missing proof data")
    return result


def _attest(ip):
    if ip != PIN or not ipaddress.IPv4Address(ip).is_global:
        raise RouteError("Unexpected peer")
    origins = []
    for host, path in (("ipinfo.io", f"/{ip}/json"), ("ipwho.is", f"/{ip}")):
        data = _public_json(host, path)
        country = data.get("country_code") or data.get("country")
        city, region = data.get("city"), data.get("region")
        if data.get("ip") != ip or not isinstance(city, str):
            raise RouteError("Missing or mismatched peer attribution")
        origins.append(dict(source=f"https://{host}{path}", ip=ip, country=country,
                            city=city, region=region))
    if not all(o["country"] == "CN" and o["city"] in GUANGDONG and
               o["region"] in ("Guangdong", "Guangdong Province", "Guangdong Sheng")
               for o in origins):
        raise RouteError("Peer outside Guangdong")
    return origins


def _dns_proof():
    # DNS corroborates the configured peer. Other answers never become dial targets.
    reply = _public_json(DNS_HOST, DNS_PATH)
    question = reply.get("Question")
    if isinstance(question, list) and len(question) == 1:
        question = question[0]
    if (reply.get("Status") != 0 or reply.get("TC") is not False
            or reply.get("edns_client_subnet") != SUBNET
            or not isinstance(question, dict) or question.get("type") != 1
            or question.get("name", "").rstrip(".").lower() != HOST):
        raise RouteError("Unverified official DNS response")
    chain = [HOST]
    answers = reply.get("Answer", [])
    for _ in range(8):
        records = [r for r in answers if r.get("name", "").rstrip(".").lower() == chain[-1]]
        aliases = {r["data"].rstrip(".").lower() for r in records if r.get("type") == 5}
        ips = {r["data"] for r in records if r.get("type") == 1}
        if PIN in ips and not aliases:
            return dict(source="https://" + DNS_HOST + DNS_PATH, chain=chain,
                        answers=sorted(ips), pinned=PIN, utc=_utc())
        if ips or len(aliases) != 1:
            break
        target = aliases.pop()
        if not target or target in chain:
            break
        chain.append(target)
    raise RouteError("Guangdong pin absent from official DNS chain")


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
            raise RouteError("Official endpoint redirect refused")
        return response


def _dial(ip, path, expires):
    if ip != PIN or path != PATH:
        raise RouteError("Only the pinned DeepSeek chat endpoint is allowed")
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


def _checked_dns():
    for i in range(6):
        try:
            answer=_dns_proof()
        except RouteError as exc:
            if str(exc) != 'Guangdong pin absent from official DNS chain' or i==5:
                raise
            time.sleep(3)
            continue
        if answer['pinned'] != PIN or PIN != 'offline-peer-8.invalid' or PIN not in answer['answers']:
            raise RouteError("Incorrect Guangdong pin")
        return answer


def _verify(path):
    global _proof, _expires
    with _lock:
        now = time.monotonic()
        # Refresh before the 12 s dial limit. A failed refresh cannot reuse stale proof.
        if _proof is None or now + 15 >= _expires:
            _proof = None
            expires = now + TTL
            dns = _checked_dns()
            origins = _attest(PIN)
            with closing(_dial(PIN, path, expires)) as probe:
                probe.sock.settimeout(12)
                probe.request("HEAD", path, headers={"Connection": "close"})
                with probe.getresponse() as response:
                    status = response.status
                    if response.getheader("cf-ray") or status not in (200, 204, 401, 405):
                        raise RouteError(f"Unexpected official ingress HTTP {status}")
            _proof = dict(utc=_utc(), endpoint=ENDPOINT, host=HOST, peer=PIN, dns=dns,
                          http_head=status, fallback=False, origins=origins)
            _expires = expires
        return copy.deepcopy(_proof), _expires


def connect(path=PATH):
    """Return (connected HTTPSConnection, proof). Caller owns and closes it."""
    if path != PATH:
        raise RouteError("Unapproved official path")
    proof, expires = _verify(path)
    conn = _dial(proof["peer"], path, expires)
    proof.update(tls=conn.sock.version(), connected_utc=_utc())
    return conn, proof


if __name__ == "__main__":
    # No model POST. Check the separate authenticated TLS socket, then close it.
    connection, receipt = connect()
    connection.close()
    print(json.dumps(receipt, sort_keys=True))
