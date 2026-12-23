"""Trusted, Linux-only environment adapter. Never pass private data to solve()."""
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import time
from pathlib import Path

if __package__:
    from .build import ROOT, SWE_SHA, digest, read_manifest
else:
    from build import ROOT, SWE_SHA, digest, read_manifest

APP = ROOT.parents[1] / "projects" / "appworld-hld-recuris70-20261020"
FORK = "242429c188fcfd06aad13fce9a54d450470bf0ac"


def docker(*args, timeout=120):
    return subprocess.run(["docker", *args], stdout=subprocess.PIPE, timeout=timeout,
                          check=True).stdout


def bind(src, dst, read_only=True):
    return ["--mount", f"type=bind,src={src},dst={dst}" + (",readonly" if read_only else "")]


def image_id(ref):
    result = docker("image", "inspect", "--format", "{{.Id}}", ref).decode().strip()
    if not re.fullmatch("sha256:[0-9a-f]{64}", result):
        raise RuntimeError("missing local benchmark image")
    return result


def isolated():
    return ["--user", f"{os.getuid()}:{os.getgid()}", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges", "--pids-limit", "256", "-e", "HOME=/tmp"]


def invoke(solve, job, image, args, workspace):
    env = dict(HLD_PLANNER_PROTOCOL="3", DELTA2_TASK_ID=job["task"],
               DELTA2_VALIDATION_ID=job["experiment"],
               KZ_APPWORLD="1" if job["benchmark"] == "appworld" else "0")
    if solve(dict(image=image, dockerArgs=[*isolated(), *args, "-w", workspace],
                  environment=env, workspace=workspace, taskInstructionPath="EVO_TASK.md")) is not True:
        raise RuntimeError("solver failed or has not stopped, no grade")


def app_score(report):
    passed, total, success = (report[k] for k in ("pass_count", "total_count", "success"))
    if (type(passed) is not int or type(total) is not int or type(success) is not bool
            or not (0 <= passed <= total and total > 0) or success != (passed == total)):
        raise ValueError("inconsistent AppWorld result")
    return int(success)


def public_world(data, task, public):
    if (data / "version.txt").read_text().strip() != "0.1.0":
        raise ValueError("unregistered AppWorld data")
    members = {s.strip().split(":")[0] for s in (data / "datasets/train.txt").read_text().splitlines()}
    if task not in members:
        raise ValueError("not an installed AppWorld train task")
    public.mkdir()
    for part in ["api_docs", "base_dbs", f"tasks/{task}/dbs"]:
        shutil.copytree(data / part, public / part)
    for part in ["version.txt", f"tasks/{task}/specs.json"]:
        shutil.copyfile(data / part, public / part)
    if any(public.rglob("ground_truth")):
        raise ValueError("private grader content in public data")
    spec = json.loads((public / "tasks" / task / "specs.json").read_bytes())
    user = spec.get("supervisor") or spec["main_user"]
    return (spec["instruction"] + "\n\nSimulated AppWorld time " + spec["datetime"] +
            "\nSupervisor " + json.dumps(user) +
            "\nUse python /opt/experiment/client.py with Python on stdin to run persistent "
            "AppWorld cells. For read-only checks use --read-only. Call "
            "apis.api_docs.show_app_descriptions() and consult api_docs/ for public APIs. "
            "Use collect_pages to exhaust lists. Check the target records before changing "
            "anything. Verify results via read-only public APIs. Use supervisor.complete_task "
            "exactly once, providing an answer for information requests only. Use a separate "
            "submission cell. Before submitting, compare the actual final records to the "
            "intended records, including missing and extra entries. If a pre-submission "
            "review defers that cell, no code from the deferred cell has run.\n")


def appworld(task, job, root, solve, data, image):
    image = image_id(image)
    workspace, public, world, grade = [root / name for name in ("work", "public", "world", "grade")]
    for folder in (workspace, world, grade):
        folder.mkdir()
    prompt = public_world(data, task, public)
    (workspace / "EVO_TASK.md").write_text(prompt, encoding="utf-8")
    runtime = ["world_server.py", "appworld_guard.py", "client.py", "grade.py"]
    identity = digest([task, image, prompt, [hashlib.sha256((APP / p).read_bytes()).hexdigest()
                                             for p in runtime],
                       [(str(p.relative_to(public)), hashlib.sha256(p.read_bytes()).hexdigest())
                        for p in sorted(public.rglob("*")) if p.is_file()]])
    net = "delta2-" + secrets.token_hex(10)
    docker("network", "create", "--internal", net)
    try:
        server = docker("run", "--detach", "--rm", "--network", net, "--network-alias", "world",
                        *isolated(), *bind(public, "/appworld/data"),
                        *bind(world, "/appworld/experiments", False),
                        *bind(APP / "world_server.py", "/world_server.py"),
                        *bind(APP / "appworld_guard.py", "/appworld_guard.py"),
                        image, "python", "-u", "/world_server.py", task).decode().strip()
        try:
            check = ("import urllib.request,json,time\nfor i in range(90):\n"
                     " try: d=json.load(urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=1))\n"
                     " except OSError: time.sleep(1);continue\n"
                     " print(json.dumps(d));break")
            ready = json.loads(docker("exec", server, "python", "-c", check))
            if ready["task"] != task or ready["ground_truth_loaded"] is not False:
                raise RuntimeError("unsafe AppWorld instance")
            invoke(solve, job, image, ["--network", net, *bind(workspace, "/app", False),
                                       *bind(APP / "client.py", "/opt/experiment/client.py"),
                                       *bind(public / "api_docs", "/app/api_docs")], "/app")
        finally:
            docker("stop", "--time", "3", server)
    finally:
        docker("network", "rm", net)
    if not any(f.is_file() for f in world.rglob("*")):
        raise RuntimeError("missing AppWorld snapshot")
    docker("run", "--rm", "--network", "none", *isolated(), *bind(data, "/appworld/data"),
           *bind(world, "/appworld/experiments", False), *bind(grade, "/result", False),
           *bind(APP / "grade.py", "/grade.py"), image, "python", "/grade.py", task, timeout=300)
    return identity, app_score(json.loads((grade / "result.json").read_bytes()))


def gym_score(task, report):
    # make_test_spec normalizes identifiers, including Project-MONAI__MONAI.
    if set(report) != {task.lower()}:
        raise ValueError("wrong SWE-Gym instance")
    result = report[task.lower()]
    if type(result.get("resolved")) is not bool or result.get("patch_successfully_applied") is not True:
        raise ValueError("no valid grading log")
    return int(result["resolved"])


def swegym(task, job, root, solve, parquet):
    # These are grader dependencies of the trusted host only.
    import docker as docker_sdk
    import pyarrow.parquet as pq
    from swebench.harness import run_evaluation as grading

    checkout = Path(grading.__file__).resolve().parents[2]
    rev = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=checkout, text=True).strip()
    if rev != FORK or subprocess.check_output(["git", "diff", "HEAD", "--", "swebench"], cwd=checkout):
        raise ValueError("unregistered SWE-Gym evaluator")
    if hashlib.sha256(parquet.read_bytes()).hexdigest() != SWE_SHA:
        raise ValueError("SWE-Gym training data mismatch")
    # Keep all gold fields, including the test patch, out of the solver.
    row, = pq.read_table(parquet, filters=[("instance_id", "=", task)],
                         columns=["instance_id", "repo", "base_commit", "problem_statement",
                                  "version", "test_patch", "hints_text", "PASS_TO_PASS", "FAIL_TO_PASS"]
                         ).to_pylist()
    spec = grading.make_test_spec(row)
    if spec.instance_id != task.lower() or not spec.FAIL_TO_PASS:
        raise ValueError("invalid evaluation specification")
    image = image_id(spec.instance_image_key)
    identity = digest([task, image, SWE_SHA, FORK])
    work, ref = root / "work", root / "ref"
    work.mkdir()
    ref.mkdir()
    # The solver sees only the requested tree and a synthetic one-commit .git.
    # Keep a separate baseline index outside its mounts for patch extraction.
    tools = ["run", "--rm", "--network", "none", *isolated(),
             *bind(work, "/work", False), *bind(ref, "/ref", False), image]
    docker(*tools, "bash", "-euc", """
        export GIT_INDEX_FILE=/tmp/evo-base-index
        git -c safe.directory=/testbed -C /testbed read-tree "$1"
        git -c safe.directory=/testbed -C /testbed checkout-index --all --prefix=/work/
        unset GIT_INDEX_FILE
        cd /work
        git init -q
        git add -f .
        export GIT_AUTHOR_DATE="2000-01-01T00:00:00+0000"
        export GIT_COMMITTER_DATE="$GIT_AUTHOR_DATE"
        git -c user.email=agent@example.invalid -c user.name=agent commit -qm base
        cp -r .git /ref/index
    """, "prepare", row["base_commit"])
    with (work / "EVO_TASK.md").open("x", encoding="utf8") as f:
        f.write(row["problem_statement"])
    # Only the synthetic one-commit public index. The grader and gold data
    # remain outside both task containers. Solver commits cannot hide edits.
    invoke(solve, job, image, ["--network", "none", *bind(work, "/testbed", False),
                               *bind(ref / "index", "/opt/evo-base")], "/testbed")
    patch = docker(*tools, "bash", "-euc", """
        cd /work
        export GIT_DIR=/ref/index GIT_WORK_TREE=/work
        git add -A -- . ':!EVO_TASK.md'
        git diff --cached --no-ext-diff --no-textconv --binary HEAD
    """).decode("utf-8")
    (root / "model.patch").write_text(patch, encoding="utf-8")
    if image_id(spec.instance_image_key) != image:
        raise RuntimeError("grader image changed during solve")
    # Even an empty model patch must go through the official test harness.
    pred = dict(instance_id=spec.instance_id, model_name_or_path="delta2-evo", model_patch=patch)
    client = docker_sdk.from_env()
    try:
        from .grading import grade
        result = grade(grading, spec, pred, client, root)
    finally:
        client.close()
    if not result or result[0] != spec.instance_id:
        raise RuntimeError("SWE-Gym grading incomplete")
    (root / "report.json").write_text(json.dumps(result[1]), encoding="utf-8")
    return identity, gym_score(task, result[1])


def evaluate(job, output, scratch, solve, *, manifest=ROOT / "pilot.json",
             app_data=None, app_image=None, gym_parquet=None):
    """Call solve(spec) once in a fresh environment. Return an environment digest."""
    task, = [t for t in read_manifest(manifest)["tasks"] if t["id"] == job["task"]]
    if any(task[k] != job[k] for k in ["benchmark", "group", "split"]):
        raise ValueError("job differs from training manifest")
    root, output = Path(scratch).resolve(), Path(output).resolve()
    if not output.is_dir() or (output / "official.json").exists():
        raise ValueError("expected fresh results directory")
    root.mkdir(parents=True, exist_ok=False)
    if task["benchmark"] == "appworld":
        environment, score = appworld(task["task"], job, root, solve, Path(app_data).resolve(), app_image)
    else:
        environment, score = swegym(task["task"], job, root, solve, Path(gym_parquet).resolve())
    with (output / "official.json").open("x", encoding="utf-8") as f:
        json.dump(dict(id=task["id"], score=score), f)
    return environment

