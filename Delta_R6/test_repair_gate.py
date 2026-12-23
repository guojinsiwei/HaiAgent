import io
import json
import ssl
import unittest
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, call
from urllib.error import URLError

if __package__:
    from .repair_gate import patch_gate
else:
    from repair_gate import patch_gate


BASE = (Path(__file__).parent / "reference" / "gate.py").read_text(encoding="utf8")
FIRST = "https://ipinfo.io/86.53.207.207/json"
SECOND = "https://ipwho.is/86.53.207.207"


def geo(**overrides):
    data = dict(ip="86.53.207.207", city="London", country="GB")
    return io.BytesIO(json.dumps(data | overrides).encode())


class GateTest(unittest.TestCase):
    def setUp(self):
        self.g = g = ModuleType("test_gate")
        exec(compile(patch_gate(BASE), "<offline-gate>", "exec"), g.__dict__)
        g.urlopen = Mock(side_effect=[geo(), geo(country="United Kingdom", country_code="GB")])
        g.time = Mock()
        g.time.time.return_value = g.datetime.now(g.timezone.utc).timestamp()
        g.connect = Mock(side_effect=AssertionError("model connection"))
        g.dial = Mock()
        self.c = g.dial.return_value
        self.c.sock.version.return_value = "TLSv1.3"
        self.c.getresponse.return_value.status = 404

    def test_transient_geo_error_only_retries_failed_source(self):
        g = self.g
        g.urlopen.side_effect = [geo(), URLError(ssl.SSLEOFError()), TimeoutError(), geo()]
        proof = g.verify()
        self.assertIs(proof, g.verify())
        self.assertEqual([v["source"] for v in proof["origins"]], [FIRST, SECOND])
        self.assertEqual(proof["peer"], "86.53.207.207")
        self.assertFalse(proof["fallback"])
        self.assertEqual(g.urlopen.call_args_list,
                         [call(FIRST, timeout=15)] + [call(SECOND, timeout=15)] * 3)
        self.assertEqual(g.time.sleep.call_args_list, [call(1), call(2)])
        g.dial.assert_called_once()
        self.c.request.assert_called_once_with("HEAD", "/v1/responses", headers={"Connection": "close"})

    def test_expired_proof_never_authorizes_after_retries_exhausted(self):
        g = self.g
        g.verify()
        g.time.time.return_value += 1210
        g.urlopen = Mock(side_effect=URLError(ssl.SSLEOFError()))
        with self.assertRaises(URLError):
            g.verify()
        self.assertEqual(g.urlopen.call_count, 3)
        self.assertEqual(g.time.sleep.call_args_list, [call(1), call(2)])
        g.dial.assert_called_once()

    def test_invalid_geography_and_certificate_fail_immediately(self):
        for item, error in [(geo(city="Los Angeles", country="US"), RuntimeError),
                            (geo(ip="192.0.2.1"), RuntimeError),
                            (io.BytesIO(b"{"), ValueError),
                            (URLError(ssl.SSLCertVerificationError()), URLError)]:
            with self.subTest(error=error):
                self.g.urlopen = Mock(side_effect=[geo(), item])
                with self.assertRaises(error):
                    self.g.verify()
                self.assertIsNone(self.g.proof)
                self.assertEqual(self.g.urlopen.call_count, 2)
                self.g.dial.assert_not_called()
                self.g.time.sleep.assert_not_called()

    def test_head_is_bounded_and_reconnects(self):
        self.c.getresponse.side_effect = ssl.SSLEOFError()
        with self.assertRaises(ssl.SSLEOFError):
            self.g.verify()
        self.assertEqual(self.g.dial.call_count, 3)
        self.assertEqual(self.c.close.call_count, 3)
        self.assertEqual(self.g.urlopen.call_count, 2)
        self.assertIsNone(self.g.proof)

    def test_invalid_head_status_rejected_without_retry(self):
        self.c.getresponse.return_value.status = 429
        with self.assertRaisesRegex(RuntimeError, "unavailable"):
            self.g.verify()
        self.g.dial.assert_called_once()
        self.g.time.sleep.assert_not_called()

    def test_pinned_dial_post_and_metering_unchanged(self):
        revised = patch_gate(BASE)
        self.assertEqual(BASE.split("def verify()")[0], revised.split("def _ingress_probe(")[0])
        self.assertEqual(BASE.split("def ledger_usage(")[1], revised.split("def ledger_usage(")[1])
        with self.assertRaisesRegex(ValueError, "source"):
            patch_gate(BASE.replace("86.53.207.207", "192.0.2.1"))


if __name__ == "__main__":
    unittest.main()
