"""One bounded no-model check per completed Pro V2 image, no automatic paid dispatch."""
import concurrent.futures
import json
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent


def verify(index, task):
    name = "pro-check-%02d" % index
    with (HERE / (name + ".log")).open("xb") as log:
        result = subprocess.run([sys.executable, "-B", str(HERE / "smoke_swe.py"),
                                 "swepro", name, task], stdout=log, stderr=log, timeout=7200)
    return result.returncode


def main():
    remaining = {task: index for index, task in enumerate(
        json.loads((HERE / "pro-files.json").read_text()), 1)
                 if not any(HERE.glob("pro-check*/" + task))}
    end = time.monotonic() + 3600
    pending = {}
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        while remaining and time.monotonic() < end:
            for line in (HERE / "pull.log").read_text().splitlines():
                fields = line.split()
                if len(fields) != 2 or fields[0] not in remaining:
                    continue
                task, code = fields
                index = remaining.pop(task)
                if code == "0":
                    pending[pool.submit(verify, index, task)] = task
                else:
                    print("pull_failed", task, flush=True)
            if remaining:
                time.sleep(10)
        for f in concurrent.futures.as_completed(pending):
            print("control", pending[f], f.result(), flush=True)
    if remaining:
        print("not_ready", list(remaining), flush=True)


if __name__ == "__main__":
    main()
