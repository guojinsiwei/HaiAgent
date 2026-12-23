import copy
import unittest

from delta2_evo.datasets.grade_audit import audit_verdict


def report(*misses, targets=()):
    return dict(resolved=False, patch_successfully_applied=True, tests_status={
        "FAIL_TO_PASS": dict(success=["suite.py::test_target"], failure=list(targets)),
        "PASS_TO_PASS": dict(success=[], failure=list(misses)),
    })


ESCAPED = r"""suite.py::test_bytes[\xe2\xaa\xb601-False] PASSED
PASSED suite.py::test_input[uuid-\x124Vx]
2 passed
"""
BYTES = "suite.py::test_bytes[\xe2\xaa\xb601-False]"
UUID = "suite.py::test_input[uuid-\x124Vx]"
NETWORK = """_________ Csv.test_load _________
E    botocore.errorfactory.NoSuchBucket: An error occurred (NoSuchBucket) when calling the list operation
_________ Columnar.test_download[remote] _________
E    botocore.exceptions.ClientError: An error occurred (403) when calling the metadata operation
===== short test summary info =====
FAILED test_data.py::Csv::test_load - AssertionError
FAILED test_data.py::Columnar::test_download[remote]
"""
CSV = "test_data.py::Csv::test_load"
COLUMN = "test_data.py::Columnar::test_download[remote]"


class TestGradeAudit(unittest.TestCase):
    def test_unique_escaped_ids_keep_official_report_intact(self):
        row = report(BYTES, UUID)
        original = copy.deepcopy(row)
        self.assertEqual(audit_verdict(ESCAPED, row), ["test_id_escape_mismatch"])
        self.assertEqual(row, original)
        self.assertEqual(audit_verdict(ESCAPED, report(BYTES, targets=[UUID])),
                         ["test_id_escape_mismatch"])

    def test_ambiguous_literal_partial_or_negative_matches_are_insufficient(self):
        for text in (ESCAPED.replace("PASSED", "FAILED"),
                     ESCAPED.replace(r"\x12", r"\\x12"),
                     ESCAPED + "FAILED " + UUID + "\n",
                     ESCAPED + r"FAILED suite.py::test_input[uuid-\x124Vx]",
                     ESCAPED + r"PASSED suite.py::test_input[uuid-\x12\x34Vx]",
                     ESCAPED.replace(r"\x12", r"\u0012")):
            self.assertEqual(audit_verdict(text, report(BYTES, UUID)), [])
        self.assertEqual(audit_verdict(ESCAPED, report(BYTES, UUID, CSV)), [])

    def test_external_service_tracebacks_must_match_every_regression(self):
        self.assertEqual(audit_verdict(NETWORK, report(CSV, COLUMN)), ["external_service_failure"])
        for change in (NETWORK.replace("Columnar.test_download", "Other.test_download"),
                       NETWORK.replace("(403)", "(404)"),
                       NETWORK.replace("FAILED test_data", "PASSED test_data"),
                       NETWORK.replace("E    ", "Warning: ")):
            self.assertEqual(audit_verdict(change, report(CSV, COLUMN)), [])

    def test_concurrent_solution_failures_are_not_excused(self):
        self.assertEqual(audit_verdict(NETWORK, report(CSV, targets=[COLUMN])), [])
        self.assertEqual(audit_verdict(NETWORK, report(CSV, COLUMN, "suite.py::test_real")), [])
        self.assertEqual(audit_verdict(NETWORK, report()), [])

    def test_success_bad_patch_and_absent_report_are_left_alone(self):
        row = report(CSV, COLUMN)
        for change in [dict(resolved=True), dict(patch_successfully_applied=False),
                       dict(tests_status=None), dict(tests_status={})]:
            self.assertEqual(audit_verdict(NETWORK, row | change), [])
