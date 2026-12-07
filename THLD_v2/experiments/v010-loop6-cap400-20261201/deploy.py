"""Build a fresh Linux THLD v2 runtime and freeze the six-task paired pilot."""
from pathlib import Path
import hashlib
import json
import py_compile
import shutil
import socket
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parent
OLD = Path("/mnt/data3/surf3/t-hld-v053-loop6-cap400-20261201")
TASKS = ["portfolio-optimization", "tune-mjcf", "largest-eigenval", "model-extraction-relu-logits", "dna-assembly", "regex-chess"]
SOURCE_SHA256 = "e4af235da7a131ee7195f277e76a685d841ded0f3d5d8ba005875207d11612b8"

assert socket.gethostname() == "l20-G8600-V7"
assert OLD.joinpath("finished.json").exists() and not ROOT.joinpath("ready.json").exists()
assert hashlib.sha256((ROOT / "thld-v2-0.1.0.tgz").read_bytes()).hexdigest() == SOURCE_SHA256

old_ready = json.loads((OLD / "ready.json").read_text())
specs = {spec["task"]: spec for spec in old_ready["tasks"]}
chosen = [specs[task] for task in TASKS]
for spec in chosen:
    for name, digest in spec["task_pins"].items():
        actual = hashlib.sha256((Path(spec["base"]) / "dependencies/official/tasks" / spec["task"] / name).read_bytes()).hexdigest()
        assert actual == digest

for name in ["python-runtime.tar.gz", "entry_harbor.py", "environment_start.py", "storage_guard.py", "migrated_proxy.py", "preflight_guard.py", "verifier_prerequisite.py", "historical-hld.json"]:
    shutil.copy2(OLD / name, ROOT / name)
for name in ["venv", "tools"]:
    (ROOT / name).symlink_to((OLD / name).resolve(), target_is_directory=True)

stage = ROOT / "runtime-stage"
stage.mkdir()
subprocess.run(["tar", "-xzf", str(OLD / "runtime.tar.gz"), "-C", str(stage)], check=True)
method = stage / "thld"
for child in list(method.iterdir()):
    if child.name != "node_modules":
        shutil.rmtree(child) if child.is_dir() else child.unlink()
with tempfile.TemporaryDirectory(dir=ROOT) as temporary:
    subprocess.run(["tar", "-xzf", str(ROOT / "thld-v2-0.1.0.tgz"), "-C", temporary], check=True)
    package = Path(temporary) / "package"
    for child in package.iterdir():
        target = method / child.name
        shutil.copytree(child, target) if child.is_dir() else shutil.copy2(child, target)
shutil.copy2(ROOT / "entry.mjs", stage / "thld-entry.mjs")

node = stage / "node/bin/node"
tests = sorted(str(path) for path in (method / "tests").glob("*.test.mjs"))
test_run = subprocess.run([str(node), "--test", *tests], cwd=stage, text=True, capture_output=True, timeout=180)
assert test_run.returncode == 0, test_run.stdout[-3000:] + test_run.stderr[-3000:]
check_run = subprocess.run([str(node), str(method / "src/cli.mjs"), "check"], cwd=stage, text=True, capture_output=True, timeout=60)
assert check_run.returncode == 0, check_run.stdout + check_run.stderr
import_run = subprocess.run([str(node), "--input-type=module", "-e", "import {runTask} from './thld/src/dsh.mjs'; if(typeof runTask!=='function')process.exit(2)"], cwd=stage, text=True, capture_output=True, timeout=60)
assert import_run.returncode == 0, import_run.stderr

subprocess.run(["tar", "-czf", str(ROOT / "runtime.tar.gz"), "-C", str(stage), "node", "thld", "thld-entry.mjs"], check=True)
shutil.rmtree(stage)
for name in ["state", "logs"]:
    (ROOT / name).mkdir()
for path in ROOT.glob("*.py"):
    py_compile.compile(str(path), doraise=True)

ready = dict(old_ready)
ready.update(
    method="THLD_v2-0.1.0",
    tasks=chosen,
    total_tasks=6,
    fresh_tasks=6,
    concurrency=5,
    max_requests=400,
    source_package_sha256=SOURCE_SHA256,
    selection="The same six loop-heavy TB2 tasks as T-HLD 0.5.3: four historical HLD successes and two HLD-failure controls.",
    comparison="Historical HLD original paired50 and completed T-HLD 0.5.3 paired run",
    original_campaigns_remain_unchanged=True,
    automatic_paid_retries=False,
    limits={"maxRequests": 400, "maxTools": 600, "timeoutMs": 7200000, "requestTimeoutMs": 180000, "maxOutputTokens": 16384, "auxiliaryMaxOutputTokens": 16384},
)
names = ["runtime.tar.gz", "python-runtime.tar.gz", "agents.py", "entry_harbor.py", "worker.py", "coordinator.py", "environment_start.py", "storage_guard.py", "migrated_proxy.py", "preflight_guard.py", "verifier_prerequisite.py"]
ready["deployment_sha256"] = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in names}
(ROOT / "ready.json").write_text(json.dumps(ready, indent=2))
(ROOT / "ENTRY-VERIFY.json").write_text(json.dumps({"model_calls": 0, "linux_tests": 29, "cli_check": True, "import_check": True, "source_package_sha256": SOURCE_SHA256, "runtime_sha256": ready["deployment_sha256"]["runtime.tar.gz"]}, indent=2))
print(json.dumps({"deployed": True, "root": str(ROOT), "method": ready["method"], "tasks": TASKS, "concurrency": 5, "maxRequests": 400, "paid_calls": 0}))
