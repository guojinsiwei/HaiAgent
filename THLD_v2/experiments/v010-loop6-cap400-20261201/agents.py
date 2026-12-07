import json
import os
from pathlib import Path

from harbor.agents.installed.base import BaseInstalledAgent

ROOT = Path(__file__).resolve().parent


class THLDv2(BaseInstalledAgent):
    @staticmethod
    def name():
        return "thld-v2-loop6"

    async def install(self, env):
        await env.upload_file(ROOT / "runtime.tar.gz", "/installed-agent/thld-v2.tar.gz")
        result = await self.exec_as_root(env, "tar -xzf /installed-agent/thld-v2.tar.gz -C /opt", timeout_sec=180)
        if result.return_code:
            raise RuntimeError("THLD v2 runtime extraction failed")

        import hashlib

        archive = ROOT / "python-runtime.tar.gz"
        expected = "178d3d83b6e8e99285a65d3fce9c16b87952cc5efdb4d1a0e3ff3be18ff0fc9c"
        if hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
            raise RuntimeError("public HLD Python runtime identity changed")
        await env.upload_file(archive, "/installed-agent/python-runtime.tar.gz")
        result = await self.exec_as_root(
            env,
            "mkdir -p /opt/kz-python && tar -xzf /installed-agent/python-runtime.tar.gz --strip-components=1 -C /opt/kz-python && /opt/kz-python/bin/python3 --version",
            timeout_sec=180,
        )
        if result.return_code:
            raise RuntimeError("public HLD Python runtime unavailable")

        identity = await self.exec_as_agent(env, "id -u; id -g; pwd", timeout_sec=120)
        uid, gid, self.cwd = identity.stdout.strip().splitlines()[-3:]
        if not uid.isdigit() or not gid.isdigit() or self.cwd == "/":
            raise RuntimeError("invalid task identity")
        result = await self.exec_as_root(
            env,
            f"mkdir -p /logs/agent/thld-v2 && chown -R {uid}:{gid} /logs/agent/thld-v2",
            timeout_sec=120,
        )
        if result.return_code:
            raise RuntimeError("THLD v2 log directory unavailable")
        result = await self.exec_as_agent(
            env,
            "/opt/node/bin/node --check /opt/thld-entry.mjs && /opt/node/bin/node /opt/thld/src/cli.mjs check && test -w .",
            cwd=self.cwd,
            timeout_sec=120,
        )
        if result.return_code:
            raise RuntimeError("THLD v2 entry unavailable")

    async def run(self, instruction, environment, context):
        command = ["exec", "-T", "-w", self.cwd]
        if environment.default_user is not None:
            command += ["-u", str(environment.default_user)]
        payload = {"task": instruction, "key": os.environ["THLD_MODEL_KEY"]}
        result = await environment._run_docker_compose_command(
            command + ["main", "/opt/node/bin/node", "/opt/thld-entry.mjs"],
            stdin_data=json.dumps(payload).encode(),
            check=False,
            timeout_sec=None,
        )
        context.metadata = {"agent_return_code": result.return_code, "method": "THLD_v2-0.1.0", "paid_retries": 0}
        (self.logs_dir / "transport-result.json").write_text(json.dumps(context.metadata))
        (self.logs_dir / "transport-output.txt").write_text((result.stdout or "") + "\n" + (result.stderr or ""))


class Offline(THLDv2):
    @staticmethod
    def name():
        return "thld-v2-offline"

    async def run(self, instruction, environment, context):
        context.metadata = {"paid_calls": 0, "offline": True}
