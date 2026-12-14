"""Harbor adapter shared by the two evidence search engines."""

import json
import os
from pathlib import Path
import shlex
import tempfile

from harbor.agents.installed.base import BaseInstalledAgent
from relay import gateway, MODEL
from surf3_sidecar import host_budget, sidecar, trial_network

ROOT = Path(__file__).resolve().parent
PYTHON = "/opt/delta-python/bin/python3"
RUN_ROOT = "/tmp/delta-search"


class SearchAgent(BaseInstalledAgent):
    @staticmethod
    def name():
        return "delta-search"

    async def check(self, env, command, *, root=False, timeout=90):
        run = self.exec_as_root if root else self.exec_as_agent
        result = await run(env, command, timeout_sec=timeout)
        if result.return_code:
            raise RuntimeError(f"Container preflight failed ({result.return_code}): {result.stderr[-1600:]}")
        return result.stdout

    async def install(self, env):
        self.module = os.environ["DELTA_SEARCH_MODULE"]
        if self.module not in {"evidence_mcts", "evidence_bestfgs"}:
            raise ValueError("Unexpected Delta Search module")
        portable = Path(os.environ["DELTA_SEARCH_PYTHON"])
        await env.upload_file(portable, "/installed-agent/portable.tar.gz")
        await self.check(env, "mkdir -p /opt/delta-python && "
                         "tar -xzf /installed-agent/portable.tar.gz --strip-components=1 -C /opt/delta-python",
                         root=True, timeout=180)
        await env.upload_file(ROOT / "source.tar.gz", "/installed-agent/source.tar.gz")
        uid, gid, cwd = (await self.check(env, "id -u && id -g && pwd")).strip().splitlines()[-3:]
        if not uid.isdigit() or not gid.isdigit() or not cwd.startswith("/") or cwd == "/":
            raise RuntimeError("Invalid official task identity")
        self.cwd = cwd
        await self.check(env, "mkdir -p /installed-agent/src /logs/agent && "
                         "tar -xzf /installed-agent/source.tar.gz -C /installed-agent/src && "
                         f"chown {uid}:{gid} /logs/agent", root=True)
        await self.check(env, f"PYTHONPATH=/installed-agent/src {PYTHON} -B -m {self.module} --help >/dev/null")
        (self.logs_dir / "installation.json").write_text(json.dumps(dict(
            module=self.module, uid=uid, gid=gid, cwd=cwd,
            source_sha256=os.environ["DELTA_SEARCH_SOURCE_SHA"], cli=True,
        )))

    async def run(self, instruction, environment, context):
        if os.environ.get("DELTA_SEARCH_OFFLINE") == "1":
            context.metadata = {"paid_calls": 0, "cli_smoke": True}
            return

        argv = [
            PYTHON, "-B", "-m", self.module, "--provider", "deepseek", "--model", MODEL,
            "--workspace", self.cwd, "--run-root", RUN_ROOT, "--goal", instruction,
            "--success-criterion", "Complete all task instructions and check the result independently.",
            "--constraint", "Work only on public files in this task workspace. Do not read official verifier files or solution files.",
            "--max-iterations", "120", "--max-tool-calls", "600", "--budget-multiplier", "1",
            "--model-timeout", "120", "--model-max-wall-time", "300",
            "--model-request-attempts", "3", "--model-parse-attempts", "3",
            "--temperature", "0.2", "--reasoning-effort", "high", "--solve-reasoning-effort", "max",
        ]
        # Submit the chosen snapshot even when the search exhausts its budget.
        # Recheck the reported source before handing it to the official verifier.
        copy = (
            "import json,shutil,sys; from pathlib import Path; "
            "reports=[Path('/logs/agent/search.json'),Path('/tmp/delta-search/search_checkpoint.json')]; "
            "report=next(p for p in reports if p.is_file() and p.stat().st_size); "
            "data=json.loads(report.read_text()); src=Path(data['best_workspace']).resolve(strict=True); "
            "assert src.is_dir() and src.is_relative_to('/tmp/delta-search'); "
            "shutil.copytree(src,sys.argv[1],symlinks=True,dirs_exist_ok=True)"
        )
        trial_env = ["exec", "-T", "-w", self.cwd]
        if environment.default_user is not None:
            trial_env += ["-u", str(environment.default_user)]
        # This path is deliberately short for the Unix-domain socket limit.
        with tempfile.TemporaryDirectory(prefix="dbfgs-") as private:
            address = Path(private) / "model.sock"
            with (
                gateway(self.logs_dir / "deepseek-usage.jsonl") as url,
                host_budget(url, address),
                sidecar(trial_network(environment), "solver", address) as ip,
            ):
                argv += ["--base-url", f"http://{ip}:55919/v1"]
                command = (
                    f"export PYTHONPATH=/installed-agent/src DEEPSEEK_API_KEY=local-model-gateway; "
                    f"export NO_PROXY={ip},localhost,127.0.0.1 no_proxy={ip},localhost,127.0.0.1; "
                    f"status=0; {shlex.join(argv)} > /logs/agent/search.json 2> /logs/agent/progress.log || status=$?; "
                    f"printf '%s\n' \"$status\" > /logs/agent/exit-code.txt; "
                    f"{shlex.join([PYTHON, '-B', '-c', copy, self.cwd])}"
                )
                result = await environment._run_docker_compose_command(
                    trial_env + ["main", "sh", "-c", command], check=False, timeout_sec=7200,
                )
        context.metadata = {"module": self.module, "submission_return_code": result.return_code}
        if result.return_code:
            raise RuntimeError(f"Search submission failed with return code {result.return_code}")
