"""Stage attested offline dependency caches after solving; keep official tests intact."""
import contextlib,hashlib,importlib.util,json,shlex,threading
from pathlib import Path
ROOT=Path(__file__).resolve().parent
PYTORCH_DEBS_SHA='f3fb35c8e44270fc77ce287a73779695b9721cc595621830254c88a26451b9a7'
PYTORCH_INSTALL='\nset -eu\nexport DEBIAN_FRONTEND=noninteractive\ntest ! -L /tmp/kz-verifier-debs.tar\nprintf \'%s  %s\\n\' f3fb35c8e44270fc77ce287a73779695b9721cc595621830254c88a26451b9a7 /tmp/kz-verifier-debs.tar | sha256sum -c -\ndebs=$(mktemp -d /tmp/kz-verifier-debs.XXXXXX)\ntrap \'rm -rf "$debs"\' EXIT\ntar -xf /tmp/kz-verifier-debs.tar -C "$debs"\nrm /tmp/kz-verifier-debs.tar\ndpkg --unpack "$debs"/*.deb\ndpkg --configure --pending\nfor package in curl ffmpeg libsm6 libxext6 libgl1; do\n test "$(dpkg-query -W -f=\'${Status}\' "$package")" = \'install ok installed\'\ndone\nldconfig -p | grep -F \'libGL.so.1\'\ncat > /opt/kz-verifier/shims/apt-get <<\'EOF\'\n#!/bin/sh\ncase "$*" in\n update) exit 0 ;;\n \'install -y curl ffmpeg libsm6 libxext6\')\n  for package in curl ffmpeg libsm6 libxext6 libgl1; do\n   test "$(dpkg-query -W -f=\'${Status}\' "$package")" = \'install ok installed\' || exit 1\n  done\n  exit 0 ;;\nesac\nexec /usr/bin/apt-get "$@"\nEOF\nchmod 755 /opt/kz-verifier/shims/apt-get\n'
class VerifierInfrastructureError(RuntimeError):pass
from surf3_sidecar import verifier_network
def validate_test_report(verifier):
 path=verifier.trial_paths.verifier_dir/'ctrf.json'
 if not path.is_file():raise VerifierInfrastructureError('Official test report missing; inspect test-stdout.txt. No score accepted.')
 try:report=json.loads(path.read_text())
 except ValueError as e:raise VerifierInfrastructureError('Malformed official test report') from e
 result=report.get('results',{});summary=result.get('summary',{});tests=result.get('tests',[])
 if type(summary.get('tests')) is not int or summary['tests']<=0 or len(tests)!=summary['tests']:
  raise VerifierInfrastructureError('Official tests did not execute completely; no score accepted')
 if any(t.get('status') not in ('passed','failed','skipped','pending','other') for t in tests):raise VerifierInfrastructureError('Unknown test result status')
 reward=verifier.trial_paths.verifier_dir/'reward.txt'
 if reward.exists() and reward.read_text().strip()=='1' and any(t.get('status')=='failed' for t in tests):raise VerifierInfrastructureError('Reward contradicts official test report')
async def prepare_verifier(verifier):
 name=verifier.task.paths.task_dir.name;folder=ROOT/'dependency-cache'/name
 # Match the declared single CPU; unbounded BLAS/OpenMP workers caused scoring timeouts.
 if name=='torch-pipeline-parallelism':
  verifier.verifier_env=dict(verifier.verifier_env or {},OMP_NUM_THREADS='1',MKL_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
 spec=json.loads((folder/'ready.json').read_text());archive=folder/'dependencies.tar'
 if hashlib.sha256((verifier.task.paths.task_dir/'tests/test.sh').read_bytes()).hexdigest()!=spec['test_sha256']:raise VerifierInfrastructureError('Official test script changed')
 with archive.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
 if archive.is_symlink() or digest!=spec['archive_sha256']:raise VerifierInfrastructureError('Dependency archive drift')
 env=verifier.environment;target='/tmp/kz-score-deps.tar'
 await env.upload_file(archive,target)
 command=f"""set -eu
test ! -L {target}
test ! -L /opt/kz-verifier
printf '%s  %s\\n' {shlex.quote(digest)} {target} | sha256sum -c -
tar -xf {target} -C /opt
rm {target}
mkdir -p /opt/kz-verifier/shims "$HOME/.local/bin"
cp /opt/kz-verifier/bin/uv /opt/kz-verifier/bin/uvx "$HOME/.local/bin/"
cat > "$HOME/.local/bin/env" <<'EOF'
export PATH="/opt/kz-verifier/shims:$HOME/.local/bin:$PATH"
EOF
cat > /opt/kz-verifier/offline-install.sh <<'EOF'
#!/bin/sh
set -eu
mkdir -p "$HOME/.local/bin"
cp /opt/kz-verifier/bin/uv /opt/kz-verifier/bin/uvx "$HOME/.local/bin/"
EOF
cat > /opt/kz-verifier/shims/curl <<'EOF'
#!/bin/sh
for arg in "$@"; do
 if [ "$arg" = 'https://astral.sh/uv/0.9.5/install.sh' ]; then cat /opt/kz-verifier/offline-install.sh; exit 0; fi
done
exec /usr/bin/curl --retry 3 --retry-all-errors --connect-timeout 30 "$@"
EOF
chmod 755 /opt/kz-verifier/shims/curl
"""

 if name=='pytorch-model-cli':
  system_bundle=ROOT/'pytorch-verifier-debs.tar'
  with system_bundle.open('rb') as stream:system_hash=hashlib.file_digest(stream,'sha256').hexdigest()
  if system_bundle.is_symlink() or system_hash!=PYTORCH_DEBS_SHA:raise VerifierInfrastructureError('System dependency archive drift')
  sys_target='/tmp/kz-verifier-debs.tar'
  await env.upload_file(system_bundle,sys_target)
  command += "\n"+PYTORCH_INSTALL
 result=await env.exec(command=command,user='root',timeout_sec=900)
 (verifier.trial_paths.verifier_dir/'dependency-bootstrap.log').write_text((result.stdout or '')+'\n'+(result.stderr or ''))
 if result.return_code:raise VerifierInfrastructureError('Offline dependency staging failed')
 verifier.verifier_env=dict(verifier.verifier_env or {},PATH='/opt/kz-verifier/shims:/root/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin',UV_CACHE_DIR='/opt/kz-verifier/cache',UV_PYTHON_INSTALL_DIR='/opt/kz-verifier/python',UV_OFFLINE='true',UV_PYTHON_DOWNLOADS='never',UV_INDEX_URL=spec.get('dependency_index','https://pypi.org/simple'),UV_LINK_MODE='copy',PIP_NO_INDEX='1',PIP_FIND_LINKS='/opt/kz-verifier/wheels',PIP_DISABLE_PIP_VERSION_CHECK='1')
 # Prove the same dependency resolution works with networking disabled before
 # entering Harbor's original verifier timeout. Test assertions remain untouched.
 if spec['kind']=='uv':
  cmd='/opt/kz-verifier/bin/uvx --offline '+shlex.join(spec['args'][1:])
 else:cmd='python -m pip install --no-index --find-links=/opt/kz-verifier/wheels '+shlex.join(spec['args'][6:])+' --break-system-packages'
 result=await env.exec(command=cmd,user='root',env=verifier.verifier_env,timeout_sec=600)
 (verifier.trial_paths.verifier_dir/'offline-resolution.log').write_text((result.stdout or '')+'\n'+(result.stderr or ''))
 if result.return_code:raise VerifierInfrastructureError('Offline dependency resolution failed')
