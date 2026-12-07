"""Run the historical Recuris solver on the current eight-task TB2 environment."""
import argparse
import copy
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile


BASE = Path("/mnt/sdb/home/lizh639")
CONTROL = BASE / "tb2-hld-v7-frozen-control8-20261203"
CANDIDATE = BASE / "tb2-hld-v7-review-recovery8-20261203"
HISTORY = BASE / "tb2-hld-recuris50-20261020"
TARGET = BASE / "tb2-recuris-control8-20261203"
HISTORICAL_SHA = "f4ff20e6c6767496db70a04b3b2f6686a33fc28f0a1dc80ada248a0719daaf0a"
PLUGIN_SHA = "64b623381cde988b4b1a21cca2ebdb3537564595a00fb72dbfa18cf0131253f9"
METHOD = "Recuris historical 64b623381cde"
MODULES = ["recuris-dsh/src/plugin.mjs", "dsh-baselines/src/plugin.mjs",
           "dsh-baselines/src/bridge.mjs", "dsh-baselines/src/transport.mjs"]
EXPERIMENT = dict(task_count=8, trial_count=8, concurrency=8, solver_seconds=7200,
                  paid_attempts_per_arm_task=1, per_run_cny=20, campaign_cny=160)


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def replace(body, old, new):
    check(body.count(old) == 1, "Template drift: " + old)
    return body.replace(old, new)


def mutate(file, changes):
    body = file.read_text(encoding="utf-8")
    for old, new in changes:
        body = replace(body, old, new)
    file.write_text(body, encoding="utf-8")


def add_bytes(archive, item, body):
    member = copy.copy(item)
    member.size = len(body)
    archive.addfile(member, io.BytesIO(body))


def build_runtime(root):
    historical = HISTORY / "runtime-final.tar.gz"
    check(sha(historical) == HISTORICAL_SHA, "Historical Recuris archive drift")
    known = {k: v for k, v in read(HISTORY / "algorithm-source-lock.json").items()
             if k.startswith(("recuris-dsh/", "dsh-baselines/"))}
    check(known.get(MODULES[0]) == PLUGIN_SHA, "Historical Recuris plugin identity drift")
    current = CONTROL / "hld-old.tar.gz"
    check(sha(current) == read(CONTROL / "ready.json")["files"][current.name], "Current runtime drift")
    with tarfile.open(historical) as old, tarfile.open(current) as ref, \
            tarfile.open(root / "recuris.tar.gz", "w:gz", compresslevel=2) as out:
        def read_member(archive, name):
            return archive.extractfile(name).read()
        old_entry = read_member(old, "kz/container-run.mjs").decode()
        marker = "if(bundle.arm==='recuris'){"
        branch = marker + old_entry.split(marker, 1)[1].split("args.push('--json','-');", 1)[0]
        check(all(s in branch for s in ("model:'deepseek-flash'", "temperature:0", "maxTokens:16384",
                                        "apiRequests:400,tools:600,wallSeconds:7200", "crossTaskMemory:false")),
              "Historical Recuris route or limits drift")
        checksums = {}
        for name in known:
            check(digest(read_member(old, name)) == known[name], "Historical source drift: " + name)
        for item in old:
            name = item.name
            use = name in known or name in ("recuris-dsh/worker.py", "recuris-dsh/package.json",
                    "dsh-baselines/package.json", "recuris-dsh/vendor/terminal_seed.json")
            use |= name.startswith("recuris-dsh/vendor/recuris/") and name.endswith(".py")
            if use and item.isfile():
                body = read_member(old, name)
                checksums[name] = digest(body)
                add_bytes(out, item, body)
            elif name in ("recuris-dsh/node_modules", "dsh-baselines/node_modules"):
                check(item.issym() and item.linkname == "../kz/node_modules", "Historical dependency link drift")
                out.addfile(item)
        check(set(MODULES + ["recuris-dsh/worker.py", "recuris-dsh/vendor/terminal_seed.json"]) <= checksums.keys(),
              "Incomplete Recuris runtime")
        lock = dict(method=METHOD, src="/opt", sources=checksums, modules=MODULES)
        entry = read_member(ref, "kz/container-run.mjs").decode()
        entry = replace(entry, "!['hld-old','hld-new'].includes(bundle.arm)", "bundle.arm!=='recuris'")
        entry = replace(entry, "PAIRED_ARM:'kz'", "PAIRED_ARM:'dsh'")
        start = entry.index("env.HLD_CLI_CRITIC=")
        end = entry.index("const args=", start)
        entry = entry[:start] + entry[end:]
        start = entry.index("for(const patch of ")
        end = entry.index("args.push('--json','-');", start)
        entry = entry[:start] + ("for(const patch of ['config/common.patch.yml','route.patch.yml',"
            "'.runtime/transport.patch.yml'])args.push('--patch','/opt/kz/'+patch);\n") + branch + entry[end:]
        proof = read_member(ref, "kz/tb2-source-proof.mjs").decode()
        proof = replace(proof, "join, basename", "join, relative")
        proof = replace(proof, "const name = basename(path);", "const name = relative(state.root, path);")
        proof, count = re.subn(r"^const required = [^\n]+", "const required = "+json.dumps(MODULES)+";",
                              proof, flags=re.M)
        check(count == 1, "Source proof manifest drift")
        patches = {"kz/container-run.mjs": entry.encode(), "kz/tb2-source-proof.mjs": proof.encode(),
                   "kz/pilot-source-lock.json": json.dumps(lock).encode()}
        for item in ref:
            if item.name in patches:
                add_bytes(out, item, patches.pop(item.name))
            elif not item.name.startswith("hld-old/") and item.name != "hld-old":
                out.addfile(item, ref.extractfile(item) if item.isfile() else None)
        check(not patches, "Runtime template missing a patched entry")
    save(root / "algorithm-source-lock.json", {**lock, "arms": {"recuris": lock}})
    return checksums


def prepare(root):
    seals = read(CONTROL / "ready.json")["files"]
    for name, expected in seals.items():
        if not (name.endswith(".py") or name in ("python-runtime.tar.gz", "verifier-deps.tar.gz",
               "experiment.json", "tasks.json", "historical-control.json", "protocol-recovery-lock.json")):
            continue
        check(sha(CONTROL / name) == expected, "Control file drift: " + name)
        shutil.copy2(CONTROL / name, root / name)
    (root / "venv").symlink_to((CONTROL / "venv").resolve(), target_is_directory=True)
    for folder in ("dependencies", "dependency-cache"):
        shutil.copytree(CONTROL / folder, root / folder)
    for name, expected in read(root / "dependencies/ready.json")["files"].items():
        check(sha(root / "dependencies" / name) == expected, "Official task, verifier or proxy drift: "+name)
    selection = read(root / "historical-control.json")["tasks"]
    names = [row["name"] for row in selection]
    check(len(set(names)) == 8, "Expected eight distinct paired tasks")
    for row in selection:
        cache = root / "dependency-cache" / row["name"]
        check(sha(cache / "ready.json") == row["cache_manifest_sha256"]
              and sha(cache / "dependencies.tar") == row["cache_archive_sha256"], "Task cache drift: "+row["name"])
    comparison = read(CONTROL / "experiment.json")
    check(comparison == read(CANDIDATE / "experiment.json") == EXPERIMENT, "Comparison resource drift")
    profile = read(CONTROL / "budget-profile.json")
    candidate = read(CANDIDATE / "budget-profile.json")
    check({k:v for k,v in profile.items() if k != "jobs"} == {k:v for k,v in candidate.items() if k != "jobs"},
          "Comparison model/budget profile drift")
    rows = [dict(task=n, arm="recuris", stage="first", job="tb2-recuris-"+n, state="pending") for n in names]
    profile["jobs"] = [r["job"] for r in rows]
    save(root / "budget-profile.json", profile)
    save(root / "claimed-pending.json", {"rows": rows})
    protocol = read(CONTROL / "protocol.json")
    check(protocol["selection"] == names and protocol["model"] == "deepseek-flash"
          and protocol["temperature"] == 0 and protocol["thinking"] is False, "Model protocol drift")
    protocol.pop("candidate_source_tree")
    protocol.update(arms=[METHOD], source_by_arm={"recuris": METHOD},
                    comparison="Historical Recuris paired with the current frozen V7 and repair eight-task batches")
    save(root / "protocol.json", protocol)
    mutate(root / "experiment.py", [(repr([(n,"hld-old","first") for n in names]),
                                     repr([(n,"recuris","first") for n in names]))])
    mutate(root / "queue_policy.py", [("ARMS=('hld-old','hld-new')", "ARMS=('recuris',)")])
    mutate(root / "entry_probe.py", [("'CAMPAIGN_BUDGET_ARM':'kz'", "'CAMPAIGN_BUDGET_ARM':'dsh'")])
    mutate(root / "agents.py", [
        ("class Recuris(HLD):\n source_arm='hld-new'\n @staticmethod\n def name(): return 'hld-v7-submission-review'",
         "class Recuris(HLD):\n arm='recuris'\n source_arm='recuris'\n @staticmethod\n def name(): return 'recuris-historical-tb2'"),
        ("class OfflineRecuris(OfflineHLD):\n source_arm='hld-new'",
         "class OfflineRecuris(OfflineHLD):\n arm='recuris'\n source_arm='recuris'"),
    ])
    mutate(root / "campaign.py", [("CAMPAIGN_BUDGET_ARM='kz'", "CAMPAIGN_BUDGET_ARM='dsh'")])
    path = root / "campaign.py"
    body = path.read_text()
    with socket.socket() as proxy, socket.socket() as ledger:
        proxy.bind(("0.0.0.0", 0))
        ledger.bind(("0.0.0.0", 0))
        for pattern, new in [(r"(?m)^PORT=\d+$", f"PORT={proxy.getsockname()[1]}"),
                             (r"BudgetService\(ROOT,port=\d+\)", f"BudgetService(ROOT,port={ledger.getsockname()[1]})")]:
            body, count = re.subn(pattern, new, body)
            check(count == 1, "Campaign port template drift")
    path.write_text(body)
    files = build_runtime(root)
    # Keep the same reservations, accounting for the exact runtime size delta.
    def unpacked(path):
        with tarfile.open(path) as tar:
            return sum(f.size for f in tar if f.isfile())
    delta = unpacked(root / "recuris.tar.gz") - unpacked(CONTROL / "hld-old.tar.gz")
    save(root / "disk-reservations.json", {n:v + delta for n,v in read(CONTROL / "disk-reservations.json").items()})
    save(root / "comparison-lock.json", dict(control=str(CONTROL), candidate=str(CANDIDATE),
         historical_archive=str(HISTORY / "runtime-final.tar.gz"), historical_archive_sha256=HISTORICAL_SHA,
         recuris_sources=files, modern_transport="Same DSH, provider guard, deadline and official verifier",
         algorithm_context="Historical Recuris working memory and routing intact"))
    save(root / "ready.json", dict(passed=True, files={p.name:sha(p) for p in root.iterdir() if p.is_file()}))
    subprocess.run([str(root / "venv/bin/python"), str(path)], cwd=root, check=True)


def status():
    h = read(TARGET / "health.json")
    lock = read(TARGET / "algorithm-source-lock.json")
    report = []
    for job in h["rows"]:
        row = dict(task=job["task"], state=job["state"], preflight=job.get("preflight_ok", False))
        lives = list((TARGET / "jobs" / job["job"]).glob("*/agent/live"))
        if len(lives) == 1:
            live = lives[0]
            usage = live / "shared-state.json"
            if usage.is_file():
                u = read(usage)
                row.update(requests=u.get("requests"), tools=u.get("tools"))
            proof = live / "loaded-candidate.json"
            if proof.is_file():
                row["source_verified"] = read(proof)["loaded"] == {n:lock["sources"][n] for n in MODULES}
            paid = live / "provider-events.jsonl"
            if paid.is_file():
                rows = []
                for line in paid.read_text().splitlines():
                    try:
                        rows.append(json.loads(line))
                    except ValueError:
                        continue
                settled = [e for e in rows if e.get("event") == "settlement_attempt"]
                row.update(provider_tokens=sum(e.get("tokens") or 0 for e in settled),
                           unknown_usage=sum(not e.get("usage_known") for e in settled))
            result = live.parent.parent / "result.json"
            if result.is_file():
                row["reward"] = ((read(result).get("verifier_result") or {}).get("rewards") or {}).get("reward")
        report.append(row)
    return dict(checked_utc=datetime.now(timezone.utc).isoformat(), state=h["state"], rows=report, spending=h["spending"])


def remote(mode):
    check(socket.gethostname() == "BC-Server01", "Wrong experiment host")
    if mode == "status":
        print(json.dumps(status()))
        return
    if mode == "prepare":
        import fcntl
        with TARGET.with_suffix(".prepare.lock").open("a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            if not TARGET.exists():
                with tempfile.TemporaryDirectory(dir=BASE, prefix=".tb2-recuris-control8-") as directory:
                    stage = Path(directory) / "assembled"
                    stage.mkdir()
                    prepare(stage)
                    stage.rename(TARGET)
    check(read(TARGET / "comparison-lock.json")["historical_archive_sha256"] == HISTORICAL_SHA,
          "Existing Recuris campaign identity mismatch")
    command = [str(TARGET / "venv/bin/python"), str(TARGET / "campaign.py")]
    if mode == "prepare":
        subprocess.run(command, cwd=TARGET, check=True)
        print(json.dumps(dict(ready=True, root=str(TARGET), model_calls=0)))
    else:
        check(mode == "launch", "Invalid deployment mode")
        subprocess.run(command + ["--launch"], input=sys.stdin.read(), text=True, cwd=TARGET, check=True)


def ssh(mode, data=None, capture=False):
    import base64
    blob = base64.b64encode(gzip.compress(Path(__file__).read_bytes())).decode()
    code = "import base64,gzip;exec(gzip.decompress(base64.b64decode('" + blob + "')))"
    command = "python3 -c \"" + code + "\" --remote-" + mode
    return subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                "-o", "ConnectTimeout=12", "-i", str(Path.home()/".ssh/cubestudio_notebook"),
                "lizh639@172.16.108.236", command], input=json.dumps(data or {}),
                capture_output=capture, text=True, timeout=900, check=True)


def main():
    if len(sys.argv) == 2 and sys.argv[1].startswith("--remote-"):
        remote(sys.argv[1].removeprefix("--remote-"))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "start", "status"))
    args = parser.parse_args()
    if args.mode == "status":
        observed = json.loads(ssh("status", capture=True).stdout)
        save(Path(__file__).with_name("tb2-recuris-control8-status.json"), observed)
        print(json.dumps(observed))
        return
    ssh("prepare")
    if args.mode == "start":
        key = (Path(__file__).resolve().parents[2]/".runtime-secrets/taotoken-evolution-20261123.key").read_text().strip()
        check(key, "Missing campaign credential")
        ssh("launch", {"key": key})


if __name__ == "__main__":
    main()
