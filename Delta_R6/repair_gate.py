"""Patch only the two read-only route probes in the frozen R6 host gate."""
from hashlib import sha256


_BASE = "d8e6fb00045a2a35c86065dccc993d57c2f3a8e45cd475162feeeaca43ade19c"
_PROBE = '''def _ingress_probe(source=None):
    from urllib.error import URLError
    for attempt in range(3):
        try:
            if source is not None:
                with urlopen(source,timeout=15) as response:
                    return json.load(response)
            # One pinned TLS dial per HEAD attempt, no nested connect retries.
            with contextlib.closing(dial()) as c:
                c.sock.settimeout(15)
                tls=c.sock.version()
                c.request('HEAD','/v1/responses',headers={'Connection':'close'})
                return tls,c.getresponse().status
        except (OSError,http.client.IncompleteRead) as exc:
            cause=exc.reason if isinstance(exc,URLError) else exc
            transient=isinstance(cause,(ssl.SSLEOFError,TimeoutError,ConnectionError,
                                        http.client.IncompleteRead)) or (
                isinstance(cause,ssl.SSLError) and
                getattr(cause,'reason',None)=='UNEXPECTED_EOF_WHILE_READING')
            if not transient or attempt==2:
                raise
            time.sleep(2**attempt)

'''


def patch_gate(text: str) -> str:
    """Fail closed on source drift. Neither model POSTs nor settlement change."""
    text = text.replace("\r\n", "\n")
    if sha256(text.encode()).hexdigest() != _BASE:
        raise ValueError("unexpected R6 gate source")
    patched = text.replace("def verify():", _PROBE + "def verify():", 1)
    patched = patched.replace(
        "with urlopen(source,timeout=15) as r: info=json.load(r)",
        "info=_ingress_probe(source)", 1)
    return patched.replace(
        """        with contextlib.closing(connect()) as c:
            tls=c.sock.version()
            c.request('HEAD','/v1/responses',headers={'Connection':'close'})
            status=c.getresponse().status
            if not 200<=status""",
        """        tls,status=_ingress_probe()
        if not 200<=status""", 1)
