"""External verifier dependency staging; official assertions and grades unchanged.

Call install() before importing lifecycle_guard in a future clean deployment.
Never reload this module into a running experiment.
"""
import hashlib,shlex
from pathlib import Path

DIGEST='1d804c5dfa6da0db4a4465232ad9117003df2ea8f0fc68d9e48700d4373a4568'
SOURCE=Path('/mnt/data3/surf3/t-hld-repair04-20261130/prerequisites/extracted/usr/bin/sshpass')

def install():
    import verifier_setup
    if getattr(verifier_setup,'thld_prerequisite_installed',False):return
    original=verifier_setup.prepare_verifier
    async def prepare(verifier):
        await original(verifier)
        if verifier.task.paths.task_dir.name!='qemu-alpine-ssh':return
        if hashlib.sha256(SOURCE.read_bytes()).hexdigest()!=DIGEST:raise RuntimeError('sshpass prerequisite identity changed')
        target='/tmp/thld-sshpass';await verifier.environment.upload_file(SOURCE,target)
        command=f"set -eu; echo '{DIGEST}  {target}' | sha256sum -c -; mkdir -p /opt/thld-prerequisites; cp {target} /opt/thld-prerequisites/sshpass; chmod 755 /opt/thld-prerequisites/sshpass; /opt/thld-prerequisites/sshpass -V"
        result=await verifier.environment.exec(command=command,user='root',timeout_sec=60)
        (verifier.trial_paths.verifier_dir/'thld-prerequisite.log').write_text((result.stdout or '')+'\n'+(result.stderr or ''))
        if result.return_code:raise RuntimeError('sshpass prerequisite staging failed')
        env=dict(verifier.verifier_env or {});env['PATH']='/opt/thld-prerequisites:'+env.get('PATH','/usr/local/bin:/usr/bin:/bin');verifier.verifier_env=env
    verifier_setup.prepare_verifier=prepare
    verifier_setup.thld_prerequisite_installed=True
