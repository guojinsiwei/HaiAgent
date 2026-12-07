import json, os
from pathlib import Path
from harbor.agents.installed.base import BaseInstalledAgent

ROOT = Path(__file__).resolve().parent

class THLD(BaseInstalledAgent):
    @staticmethod
    def name(): return 'thld-tb2-failed3'

    async def install(self, env):
        await env.upload_file(ROOT/'runtime.tar.gz', '/installed-agent/thld.tar.gz')
        result = await self.exec_as_root(env, 'tar -xzf /installed-agent/thld.tar.gz -C /opt', timeout_sec=180)
        if result.return_code: raise RuntimeError('THLD runtime extraction failed')
        # Restore the same public portable interpreter available to historical HLD.
        import hashlib
        archive=ROOT/'python-runtime.tar.gz'
        expected='178d3d83b6e8e99285a65d3fce9c16b87952cc5efdb4d1a0e3ff3be18ff0fc9c'
        if hashlib.sha256(archive.read_bytes()).hexdigest()!=expected:raise RuntimeError('Public Python runtime identity changed')
        await env.upload_file(archive,'/installed-agent/python-runtime.tar.gz')
        result=await self.exec_as_root(env,'mkdir -p /opt/kz-python && tar -xzf /installed-agent/python-runtime.tar.gz --strip-components=1 -C /opt/kz-python && /opt/kz-python/bin/python3 --version',timeout_sec=180)
        if result.return_code:raise RuntimeError('Public Python runtime unavailable')

        identity = await self.exec_as_agent(env, 'id -u; id -g; pwd', timeout_sec=120)
        uid, gid, self.cwd = identity.stdout.strip().splitlines()[-3:]
        if not uid.isdigit() or not gid.isdigit() or self.cwd == '/': raise RuntimeError('Invalid task identity')
        result = await self.exec_as_root(env, f'mkdir -p /logs/agent/thld && chown -R {uid}:{gid} /logs/agent/thld', timeout_sec=120)
        if result.return_code: raise RuntimeError('THLD log directory unavailable')
        result = await self.exec_as_agent(env, '/opt/node/bin/node --check /opt/thld-entry.mjs && test -w .', cwd=self.cwd, timeout_sec=120)
        if result.return_code: raise RuntimeError('THLD entry unavailable')

    async def run(self, instruction, environment, context):
        command = ['exec', '-T', '-w', self.cwd]
        if environment.default_user is not None: command += ['-u', str(environment.default_user)]
        payload = dict(task=instruction, key=os.environ['THLD_MODEL_KEY'])
        result = await environment._run_docker_compose_command(command+['main','/opt/node/bin/node','/opt/thld-entry.mjs'], stdin_data=json.dumps(payload).encode(), check=False, timeout_sec=None)
        context.metadata = dict(agent_return_code=result.return_code, method='THLD', paid_retries=0)
        (self.logs_dir/'transport-result.json').write_text(json.dumps(context.metadata))
        (self.logs_dir/'transport-output.txt').write_text((result.stdout or '')+'\n'+(result.stderr or ''))

class Offline(THLD):
    @staticmethod
    def name(): return 'thld-tb2-offline'
    async def run(self, instruction, environment, context):
        context.metadata = dict(paid_calls=0, offline=True)
