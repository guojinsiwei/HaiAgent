"""Run on POSIX with the extracted paired-ten jobs directory as the sole argument."""
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path


HASHES = {
    "new": "ccbca62c6d7dcc7aaabbad3fbe1c7b797f1f8e43d97a19dc557649d094507dcb",
    "old": "48ef05534a679a58765800e55b7b0ada2bf42b47d5802ed6ea486b270483da09",
}

# A public API consumer. Wait until the queue is occupied before interrupting.
# The only change across the two probes is whether cleanup suspends.
PROBE = '''
import asyncio
import json
import os
import signal
import sys
from run import run_tasks

started, completed = [], []

async def job(index):
    started.append(index)
    if len(started) == 2:
        asyncio.get_running_loop().call_later(0.01, os.kill, os.getpid(), signal.SIGINT)
    try:
        await asyncio.sleep(60)
    finally:
        if sys.argv[1] == "suspending":
            await asyncio.sleep(0.045)
        completed.append(index)

async def main():
    await run_tasks([lambda i=i: job(i) for i in range(3)], 2)

try:
    asyncio.run(main())
except KeyboardInterrupt:
    pass
print(json.dumps({"started": started, "completed": completed}))
'''


def submission(jobs, arm):
    (journal,) = (jobs / f"tb2-iteration-hld-{arm}-cancel-async-tasks").glob("*/agent/live/kz/*.jsonl")
    with journal.open(encoding="utf-8") as stream:
        events = (json.loads(line) for line in stream if line.strip())
        rows = {e["evidence"]["id"]: e["evidence"] for e in events if e["event"] == "outcome"}
    source_read = rows["E12" if arm == "new" else "E202"]["stdout"]
    source = "\n".join(re.findall(r"^\d+: ?(.*)$", source_read, re.MULTILINE)) + "\n"
    if arm == "old":
        # One recorded edit follows V7's last full read of the submitted file.
        edit = json.loads(rows["E204"]["command"].removeprefix("edit "))
        assert source.count(edit["old_string"]) == 1
        source = source.replace(edit["old_string"], edit["new_string"])
    checksum = hashlib.sha256(source.encode()).hexdigest()
    expected = HASHES[arm]
    if checksum != expected or expected not in rows["E36" if arm == "new" else "E208"]["stdout"]:
        raise ValueError(f"{arm} submission does not match the archived final checksum")
    return source


def replay(jobs):
    report = {}
    for arm in HASHES:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            (workspace / "run.py").write_text(submission(jobs, arm), encoding="utf-8")
            (workspace / "probe.py").write_text(PROBE, encoding="utf-8")
            observed = {}
            for mode in ("synchronous", "suspending"):
                proc = subprocess.run([sys.executable, "-B", "probe.py", mode], cwd=workspace,
                                      check=True, capture_output=True, text=True, timeout=8)
                row = json.loads(proc.stdout)
                expected = [] if (arm, mode) == ("new", "suspending") else [0, 1]
                if sorted(row["started"]) != [0, 1] or sorted(row["completed"]) != expected:
                    raise AssertionError((arm, mode, row))
                observed[mode] = row
            report[arm] = {"sha256": HASHES[arm], **observed}
    return report


if __name__ == "__main__":
    print(json.dumps(replay(Path(sys.argv[1])), indent=2))
