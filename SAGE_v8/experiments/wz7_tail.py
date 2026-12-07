"""Bounded native continuation of the final two v8 OSWorld tests on WZ7."""
import argparse
import fcntl
from hashlib import sha256
from pathlib import Path
import subprocess
import time

import wz7_frozen as run

ROOT = run.ROOT
SCHOLAR_ERROR = "Scholar browser network preflight failed"
TAIL = ROOT / "tail-20261206"


def recovered_attempt(task):
    parent = ROOT / "test" / task["id"]
    previous = parent / "attempt-001"
    if list(parent.glob("attempt-*")) != [previous]:
        raise RuntimeError("Unexpected Scholar attempt lineage")
    grade = run.read(previous / "grade.json")
    files = ["grade.json", "setup-error.json", "cleanup-verified.json", "events.jsonl"]
    proof = run.read(TAIL / "network-preflight.json")
    endpoint = "shopping" if task["id"] == run.tasks[64]["id"] else "scholar"
    network = proof.get("checks", {}).get(endpoint, {})
    probed_at = proof.get("scholar_refreshed_at", proof["at"]) if endpoint == "scholar" else proof["at"]
    if (grade["task_sha256"] != run.case_hash(task) or grade["status"] != "setup_error"
            or grade["score"] is not None or grade.get("wz7_cleanup_verified") is not True
            or run.read(previous / "setup-error.json")["detail"] != SCHOLAR_ERROR
            or run.read(previous / "cleanup-verified.json")["removed"] is not True
            or '"event": "request"' in (previous / "events.jsonl").read_text()
            or '"event": "dispatch"' in (previous / "events.jsonl").read_text()
            or (previous / "initial.png").exists()
            or proof.get("passed") is not True or proof["target"] != "https://shopping.google.com/"
            or network.get("status") != 200 or network.get("pass_body") is not True
            or time.time() - probed_at >= 900):
        raise RuntimeError("Old setup failure or fresh network proof could not be verified")
    receipt = dict(task=task["id"], previous="attempt-001", next_attempt="attempt-002",
                   old_no_agent_requests=True, old_no_agent_actions=True, network_preflight=proof,
                   hashes={p: sha256((previous / p).read_bytes()).hexdigest() for p in files})
    run.write(TAIL / f"{endpoint}-recovery.json", receipt)
    return "attempt-002"


def refresh_scholar_proof():
    path = TAIL / "network-preflight.json"
    proof = run.read(path)
    if time.time() - proof["at"] < 900:
        return
    probe = subprocess.run(
        ["curl", "-sS", "-L", "--max-time", "22", "--proxy", "http://127.0.0.1:28791",
         "-w", "\n%{http_code}", "https://scholar.google.com/"],
        capture_output=True, timeout=24, check=True)
    body, _, code = probe.stdout.rpartition(b"\n")
    denied = any(x in body.lower() for x in
                 (b"our systems have detected unusual traffic", b"verify you are human", b"err_proxy_connection_failed"))
    if code != b"200" or len(body) < 4000 or denied:
        raise RuntimeError("Fresh Scholar connectivity check failed")
    proof["checks"]["scholar"] = dict(status=200, bytes=len(body), pass_body=True, curl=0)
    proof["scholar_refreshed_at"] = time.time()
    run.write(path, proof)


def main(index, recover=False):
    task = run.tasks[index]
    status = TAIL / f"{index+1}{'-recovered' if recover else ''}.json"
    with (ROOT / "dispatch.lock").open("a") as lock:
        if recover:
            run.write(status, dict(index=index, task=task["id"], state="waiting_for_dispatch", at=time.time()))
        deadline = time.monotonic() + (9600 if recover else 0)
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(3)
        run.configure()
        if recover:
            refresh_scholar_proof()
        if index == 64 or recover:
            attempt = recovered_attempt(task)
            original = run.attempt_for
            run.attempt_for = lambda t: attempt if t["id"] == task["id"] else original(t)
        else:
            attempt = run.attempt_for(task)
            if attempt != "attempt-001":
                raise RuntimeError("Task 66 must have no earlier attempt")
        case = ROOT / "test" / task["id"] / attempt
        identity = dict(index=index, task=task["id"], attempt=attempt)
        run.write(status, dict(**identity, state="running", at=time.time()))
        try:
            run.run_one(index, attempt)
            if not run.verified_grade(case, task):
                raise RuntimeError("Native grading or cleanup could not be verified")
        except Exception as exc:
            grade = run.read(case / "grade.json") if (case / "grade.json").exists() else {}
            run.write(status, dict(**identity, state="blocked", grade_status=grade.get("status"),
                                   reason=str(exc), at=time.time()))
            raise
        grade = run.read(case / "grade.json")
        run.write(status, dict(**identity, state="graded", score=grade["score"], at=time.time()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("task", choices=(65, 66), type=int)
    parser.add_argument("--recover", action="store_true")
    args = parser.parse_args()
    if args.recover and args.task != 66:
        parser.error("--recover explicitly continues the failed task 66")
    main(args.task-1, args.recover)
