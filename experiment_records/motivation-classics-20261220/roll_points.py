"""Find reproducible decision points in archived mini-SWE-agent event streams.

This module never executes commands. A cut is inclusive, zero-based and is a
model index, not a tool ordinal. No score, completion marker or future turn
is used to decide whether a prefix qualifies.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re


SOURCES = (
    "runs/fixed", "fourtemp-20261221/full/fixed", "runs/ead",
    "fourtemp-20261221/full/linear", "fourtemp-20261221/full/high",
)
LIMIT = 30
SUBMIT = re.compile(r"COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT|MINI_SWE_AGENT_FINAL_OUTPUT")
ENV = re.compile(
    r"^(?:E\s+)?(?:ModuleNotFoundError|ImportError|FileNotFoundError|SyntaxError):|No module named|No such file|"
    r"Permission denied|command not found|syntax error near|"
    r"command timed out|ERROR: file not found|ConnectionError|Network is unreachable|"
    r"Temporary failure in name resolution|Failed to establish a new connection|"
    r"Could not resolve host|cannot connect to|unrecognized arguments|"
    r"unexpected EOF|Expected a non-empty shell command", re.I | re.M,
)
EDIT = re.compile(
    r"\bsed\s+-\w*i\b|\b(?:git apply|patch)\s|\.write_(?:bytes|text)\(|"
    r"\bopen\((?!['\"]/tmp/)[^\n)]*,\s*(?:mode\s*=\s*)?['\"][wa+]|"
    r"\b(?:cat|tee|printf)\b[^\n]*>\s*(?:/testbed/)?[\w.][\w./-]*\.py\b"
)
RUN = re.compile(r"(?:^|[\s;(])(?:python[23]?(?:\.\d+)?|pytest|py\.test|pylint)\s")
READ = re.compile(r"^(?:grep|rg|sed -n|nl|cat|head|tail|git (?:grep|show|log))\s")
FAILED = re.compile(r"^FAILED\s+([^\s]+\.py::\S+)", re.M)
EXCEPTION = re.compile(r"^([\w.]+(?:Error|Exception):\s*[^\n]+)", re.M)
ACTION = re.compile(r"```bash\n(.*?)\n```", re.S)


def _observations(path):
    """Require a contiguous vanilla mini prefix, allowing native format errors."""
    digest = hashlib.sha256()
    index, pending, ordinal = -1, None, 0
    with path.open("rb") as events:
        for raw in events:
            try:
                row = json.loads(raw)
            except (ValueError, UnicodeError):
                return
            if not isinstance(row, dict) or type(row.get("index")) is not int:
                return
            digest.update(raw)
            if row.get("type") == "model":
                if pending is not None or row["index"] != index + 1 or row.get("omitted"):
                    return
                index = row["index"]
                response = row.get("response")
                if index >= LIMIT or not isinstance(response, str) or SUBMIT.search(response):
                    return
                actions = ACTION.findall(response)
                if len(actions) == 1:
                    pending = actions[0].strip()
                elif index == LIMIT - 1:
                    return
                continue
            if (row.get("type") != "tool" or not pending or row["index"] != index
                    or row.get("ordinal") != ordinal + 1 or row.get("command") != pending
                    or type(row.get("returncode")) is not int or not isinstance(row.get("output"), str)):
                return
            if SUBMIT.search(row["output"][:100]) or re.search(r"\bgit\s+(?:add|commit)\b", pending):
                return
            ordinal += 1
            yield row, digest.hexdigest()
            if index == LIMIT - 1:
                return
            pending = None


def _lines(output):
    # Ignore indentation, source line numbers, short boilerplate and elided text.
    if len(output) >= 10000:
        output = output[:5000] + "\n" + output[-5000:]
    lines = (re.sub(r"^\s*\d+\s+", "", x).strip() for x in output.splitlines())
    return {x for x in lines if len(x) >= 20}


def _points(path, source, task):
    seen, failures, revisits = {}, {}, []
    reads, invalid, last_edit, chosen = 0, 0, None, []
    for r, digest in _observations(path):
        i, n, cmd, out = r["index"], r["ordinal"], r["command"], r["output"]
        cmd = re.sub(r"^cd /testbed\s*&&\s*", "", cmd)
        if re.search(r"\b(?:pip[\d.]*|conda)\s+(?:install|download)|\b(?:wget|curl|git clone|git stash)\s", cmd):
            return
        if EDIT.search(cmd) and not cmd.startswith("cd /tmp"):
            last_edit = (n, i)
            reads, seen, revisits = 0, {}, []
        if r["returncode"] in (124, 125, 126, 127, 137) or ENV.search(out):
            invalid += 1
            continue
        kind, reason, evidence = None, None, []
        if RUN.search(cmd):
            # A short summary from an unrelated suite may just reflect missing
            # dependencies. Count only failures with a visible assertion.
            ids = []
            if re.search(r"AssertionError|\bassert\b|Failed:|^E +", out, re.M):
                ids = [s for s in FAILED.findall(out) if re.search(r"(?:^|/)test(?:ing|s)/", s)]
            errors = EXCEPTION.findall(out) if 'File "/testbed/' in out or "Traceback (most recent call last)" in out else []
            signatures = ids + errors
            if "AssertionError" in out:
                signatures += re.findall(r"ERROR collecting (\S+\.py)\b", out)
            repeated = next((s for s in signatures if s in failures and n - failures[s][0] <= 10), None)
            if repeated:
                kind, evidence = "repeat_failure", [failures[repeated][1], i]
                reason = "两次执行出现相同的失败记录，" + repeated[:150]
            elif last_edit and n - last_edit[0] <= 4:
                if ids and "pytest" in cmd and "/tmp/" not in cmd:
                    kind, evidence = "failed_test", [last_edit[1], i]
                    reason = "修改后运行项目测试仍有失败，" + ids[0][:150]
                elif errors and 'File "/testbed/' in out:
                    kind, evidence = "failed_check", [last_edit[1], i]
                    reason = "修改后的检查在项目代码中触发异常，" + errors[-1][:150]
            if not signatures and re.search(r"\b[1-9]\d* passed\b", out):
                failures.clear()
            for s in signatures:
                failures[s] = (n, i)
        elif READ.match(cmd) and not EDIT.search(cmd) and not r["returncode"]:
            lines = _lines(out)
            if len(lines) < 4:
                continue
            reads += 1
            previous = Counter(seen[x] for x in lines if x in seen)
            overlap = sum(previous.values())
            if overlap >= 4 and overlap >= 0.7 * len(lines):
                first = min(previous, key=lambda ix: (-previous[ix], ix))
                revisits.append((n, first, i))
                recent = [v for v in revisits if n - v[0] <= 8]
                if len(recent) >= 2 or (reads >= 8 and overlap == len(lines) and overlap >= 10):
                    kind = "revisit"
                    evidence = sorted({ix for _, a, b in recent[-2:] for ix in (a, b)})
                    reason = (f"多轮查阅后再次返回已见代码，本轮 {len(lines)} 条较长文本中"
                              f"有 {overlap} 条已读，最近 9 次工具中有 {len(recent)} 次高重合查阅")
            for x in lines:
                seen.setdefault(x, i)
        if not kind or n - invalid < 5 or (n - invalid) * 3 < (i + 1) * 2:
            continue
        if chosen and (n - chosen[0]["tools"] < 4 or chosen[0]["kind"] == kind):
            continue
        point = dict(task=task, source=source, cut=i, tools=n, kind=kind, reason=reason,
                     evidence=evidence, prefix_sha256=digest)
        chosen.append(point)
        yield point
        if len(chosen) == 2:
            return


def candidates(root: Path) -> list[dict]:
    """One point per eligible original task before offering a second point."""
    root = Path(root).resolve()
    tasks = sorted({f.parent.parent.name for f in (root / SOURCES[0]).glob("*/attempt-*/events.jsonl")})
    selected = {task: [] for task in tasks}
    for base in SOURCES:
        for task in tasks:
            dest = selected[task]
            for path in sorted((root / base / task).glob("attempt-*/events.jsonl")):
                if len(dest) == 2 or path.resolve() != path:
                    continue
                for point in _points(path, path.relative_to(root).as_posix(), task):
                    if not dest or dest[0]["kind"] != point["kind"]:
                        dest.append(point)
                    if len(dest) == 2:
                        break
    return [rows[k] for k in (0, 1) for rows in selected.values() if len(rows) > k]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=Path(__file__).resolve().parent)
    parser.add_argument("--list", action="store_true")
    opts = parser.parse_args()
    rows = candidates(opts.root)
    print(json.dumps(dict(tasks=len({r["task"] for r in rows}), points=len(rows),
                          by_source=Counter(r["source"].rsplit("/", 3)[0] for r in rows),
                          by_kind=Counter(r["kind"] for r in rows))))
    if opts.list:
        for point in rows:
            print(json.dumps(point, ensure_ascii=False))
