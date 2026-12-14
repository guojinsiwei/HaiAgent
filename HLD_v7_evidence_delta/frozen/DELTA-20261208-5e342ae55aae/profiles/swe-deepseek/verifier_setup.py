"""Validate unmodified SWE-bench Harbor verifier reports."""
import json
from pathlib import Path
from surf3_sidecar import verifier_network

class VerifierInfrastructureError(RuntimeError):
    pass

async def prepare_verifier(verifier):
    verifier.verifier_env = {
        **(verifier.verifier_env or {}),
        "UV_HTTP_TIMEOUT": "90",
        "PATH": "/root/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "UV_CONCURRENT_DOWNLOADS": "2",
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
    }

def validate_test_report(verifier):
    folder = verifier.trial_paths.verifier_dir
    name = verifier.task.paths.task_dir.name
    try:
        report = json.loads((folder / "report.json").read_bytes())[name]
        reward = (folder / "reward.txt").read_text().strip()
        status = report["tests_status"]
        fail_to_pass = status["FAIL_TO_PASS"]
        counts = [len(fail_to_pass[k]) for k in ("success", "failure")]
    except (OSError, ValueError, KeyError, TypeError) as cause:
        raise VerifierInfrastructureError("Official SWE-bench test report is missing or invalid") from cause
    if sum(counts) == 0 or type(report.get("resolved")) is not bool or reward != str(int(report["resolved"])):
        raise VerifierInfrastructureError("SWE-bench reward does not match the original test report")

_original_prepare=prepare_verifier
async def prepare_verifier(verifier):
    await _original_prepare(verifier)
    import uuid
    workspace=Path(__file__).resolve().parents[1]/'tb2-pairfill-1208'
    path='/tmp/official-parser-'+uuid.uuid4().hex
    env=verifier.environment
    result=await env.exec(command='mkdir -m 700 '+path,user='root',timeout_sec=20)
    if result.return_code: raise RuntimeError('Cannot initialize grader runtime')
    await env.upload_file(workspace/'parser-runtime.tar',path+'/runtime.tar')
    await env.upload_file(workspace/'parser-env.sh',path+'/env.sh')
    expected=(workspace/'parser-runtime.sha256').read_text().split()[0]
    script="cd "+path+" && echo '"+expected+"  runtime.tar' | sha256sum -c - && tar -xf runtime.tar && rm runtime.tar"
    result=await env.exec(command=script,user='root',timeout_sec=240)
    if result.return_code: raise RuntimeError('Cannot unpack verified grader runtime')
    verifier.verifier_env.update(BASH_ENV=path+'/env.sh',OFFICIAL_PARSER_PYTHON=path+'/python/bin/python3')
