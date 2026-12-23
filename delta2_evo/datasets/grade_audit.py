"""Conservative quarantine signals for SWE-Gym. Never change a test or score."""
from collections import defaultdict
import re


# Pytest can report the same case in verbose output and the final summary.
_STATUS = re.compile(
    r"^(?:(PASSED|FAILED|ERROR) (.+?\.py::.+?)(?: - .*)?|"
    r"(\S+\.py::.+?) (PASSED|FAILED|ERROR)(?:\s+\[\s*\d+%\])?)$"
)
_SECTION = re.compile(r"^_{3,} (?:ERROR at (?:setup|teardown) of )?(.+?) _{3,}$")
_SERVICE = re.compile(
    r"^E\s+(?:botocore\.[\w.]+: .*?\((?:403|NoSuchBucket|AccessDenied)\) when calling |"
    r"(?:[\w.]+\.)?(?:ConnectionRefusedError|EndpointConnectionError|NameResolutionError): |"
    r"RuntimeError: Could not connect to .+ server after \d+ tries|"
    r"socket\.gaierror: .*(?:Name or service not known|Temporary failure in name resolution))"
)


def _unescape(name):
    # Only the single backslash hex form used for bytes in pytest parameter IDs.
    # Other Python escapes, control characters and source Unicode stay literal.
    return re.sub(r"(?<!\\)\\x([0-9a-fA-F]{2})", lambda m: chr(int(m[1], 16)), name)


def audit_verdict(text, row):
    """Flag a negative verdict only if the discrepancy covers all required misses.

    The original report remains authoritative. A flag calls for a separate
    diagnostic, never conversion of a failure to a pass or automatic replay.
    """
    if row.get("resolved") is not False or row.get("patch_successfully_applied") is not True:
        return []
    groups = row.get("tests_status") or {}
    if not isinstance(groups, dict):
        return []
    fixed, regression = (groups.get(k) for k in ("FAIL_TO_PASS", "PASS_TO_PASS"))
    for group in (fixed, regression):
        if not isinstance(group, dict) or not isinstance(group.get("failure"), list):
            return []
    missing = fixed["failure"] + regression["failure"]
    if not missing or not all(isinstance(n, str) and "::" in n for n in missing):
        return []

    statuses = defaultdict(set)
    aliases = defaultdict(set)
    service_errors = set()
    section = None
    for line in text.splitlines():
        heading = _SECTION.match(line)
        if heading:
            section = heading[1]
        elif line.startswith(("===", "---")):
            section = None
        elif section and _SERVICE.match(line):
            service_errors.add(section)
        match = _STATUS.match(line)
        if match:
            name, status = match[2] or match[3], match[1] or match[4]
            statuses[name].add(status)
            if r"\x" in name:
                aliases[_unescape(name)].add(name)

    def escaped_pass(name):
        choices = aliases.get(name, set())
        return (name not in statuses and len(choices) == 1
                and statuses[next(iter(choices))] == {"PASSED"})

    if all(escaped_pass(n) for n in missing):
        return ["test_id_escape_mismatch"]
    # A failing target remains a task failure. Attribute external failures only
    # to regressions with both a matching failing node and its own traceback.
    if (not fixed["failure"] and fixed.get("success")
            and all(statuses.get(n) in ({"FAILED"}, {"ERROR"})
                    and n.split("::", 1)[1].replace("::", ".") in service_errors for n in missing)):
        return ["external_service_failure"]
    return []
