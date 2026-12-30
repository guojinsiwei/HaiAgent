"""Delta v4D2 official transport. Install after backend.prepare(), before workers.

Offline mode never opens a socket or reads credentials. In formal mode call
probe() once before dispatch. The existing client owns SSE, usage, version
fields, request IDs and physical.jsonl. The dispatcher owns all API slots.
"""
from contextlib import closing
from pathlib import Path
from types import FunctionType

import fork_gate as gate
import official_client as client
import official_route as route
from fork_gate import require

CTRL = Path(__file__).resolve().parent
PIN = "offline-peer-8.invalid"
HOST = "api.deepseek.com"
PATH = "/v1/chat/completions"
ENDPOINT = "https://" + HOST + PATH
MODEL = "deepseek-flash"
FP = "73542ed2c8053d571c85d712aa4ac397"
SUBNETS = ("offline-peer-6.invalid/16", "offline-peer-7.invalid/16", "offline-peer-1.invalid/16", "offline-peer-9.invalid/16",
           "offline-peer-3.invalid/16", "offline-peer-4.invalid/16", "offline-peer-5.invalid/16", "offline-peer-2.invalid/16")
STOPS = ("HOLD", "DRAIN", "USER-STOP", "STOP", "PAID_START_HOLD")
_session = None
_ready = False


def _dns_check(original):
    # Only vary the public Guangdong ECS hint. Never dial another A record.
    def proof():
        for subnet in SUBNETS:
            url = "/resolve?name=%s&type=A&edns_client_subnet=%s" % (HOST, subnet)
            check = FunctionType(original.__code__, dict(original.__globals__,
                                                         SUBNET=subnet, DNS_PATH=url))
            try:
                answer = check()
            except (OSError, ValueError):
                continue
            if answer["pinned"] == PIN and PIN in answer["answers"]:
                return dict(answer, subnet=subnet)
        raise route.RouteError("Guangdong pin absent from official DNS chain")
    return proof


def install(plan, offline):
    global _session
    require(_session is None and type(offline) is bool and gate._plan is plan
            and gate._client is gate.client is client and client.route is route
            and plan["method"] == "delta_v4d2" and plan["arms"] == ["delta_v4"]
            and plan["experiment"] == gate.B.name and gate.B == client.H
            and not gate.held(), "wrong transport session")
    require(plan["route"] == route.PIN == PIN and route.HOST == HOST
            and plan["endpoint"] == route.ENDPOINT == ENDPOINT and client.CHAT == route.PATH == PATH
            and plan["cfg"] == client.CFG == dict(group="DeepSeek official", model=MODEL,
                                                 account_reasoning=False)
            and plan["fingerprint"] == FP and plan["thinking"] == "disabled"
            and plan["temperature"]["delta_v4"] == 1.2 and plan["auxiliary_temperature"] == .3,
            "official provider drift")
    original_held, client_held = gate.held, client.held
    prior_call, connect = client.call, route.connect

    def stopped():
        return original_held() or any((CTRL / name).exists() for name in STOPS)

    def pinned(path=PATH):
        require(not offline and not gate.held() and path == PATH, "route unavailable")
        con, proof = connect(path)
        try:
            require(con.sock.getpeername() == (PIN, 443) and proof["peer"] == PIN
                    and proof["host"] == HOST and proof["endpoint"] == ENDPOINT
                    and proof["dns"]["pinned"] == PIN and PIN in proof["dns"]["answers"]
                    and proof["fallback"] is False and not con.auto_open
                    and len(proof["origins"]) == 2 and not gate.held(), "unexpected CDN")
            return con, proof
        except BaseException:
            con.close()
            raise

    def checked(folder, meta, cfg, msg, deadline=None):
        require(not offline and _ready and not gate.held() and gate._plan is plan
                and meta["plan"] == plan["id"] and meta["phase"] == "formal"
                and meta["arm"] == "delta_v4" and cfg == plan["cfg"]
                and meta["temperature"] == (1.2 if meta["role"] in gate.SOLVER else .3),
                "unverified physical request")
        result, row = prior_call(folder, dict(meta, method="delta_v4d2"), cfg, msg, deadline)
        if row.get("done") and row.get("http") == 200 and (
                row.get("returned") != MODEL or row.get("requested") != MODEL
                or row.get("fingerprint") != FP):
            gate._halt("model-fingerprint-changed", row)
            return None, dict(row, error="model mismatch")
        return result, row

    gate.held = stopped
    client.held = lambda: offline or gate.held() or client_held()
    route._dns_proof = _dns_check(route._dns_proof)
    route.connect = pinned
    client.call = checked
    _session = (plan, offline)


def probe():
    """Return JSON-safe route evidence only. No completion or model fee."""
    global _ready
    _ready = False
    require(_session and _session[0] is gate._plan and not _session[1] and not gate.held(),
            "formal route probe unavailable")
    con, proof = route.connect(PATH)
    with closing(con):
        require(bool(client.token(client.CFG["group"])) and not gate.held(),
                "official credential unavailable")
    _ready = True
    return proof
