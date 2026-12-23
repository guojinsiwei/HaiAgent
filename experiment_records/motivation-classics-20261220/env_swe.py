"""Isolated, disposable SWE-Verified containers. No credentials, host mounts or grading files in solve."""
from pathlib import Path
from hashlib import sha256
import json, os, re, subprocess as sp, uuid

ROOT = Path(__file__).resolve().parent
TASKS = ROOT / 'data' / 'tasks.json'
LOCK = '3fe2afb1964d472bfc1ce88be1faa991a8cce5b68d3ce759f28d874bed8e6e28'
LIMIT = 8 * 1024 * 1024
CLEAN = ['/usr/bin/env', '-i', 'PATH=/opt/miniconda3/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin',
         'HOME=/root', 'LANG=C.UTF-8', 'LC_ALL=C.UTF-8', 'TZ=UTC', 'PYTHONDONTWRITEBYTECODE=1',
         'OPENBLAS_NUM_THREADS=1','MKL_NUM_THREADS=1','OMP_NUM_THREADS=1','PIP_DISABLE_PIP_VERSION_CHECK=1',
         'GIT_TERMINAL_PROMPT=0','GIT_CONFIG_NOSYSTEM=1','GIT_CONFIG_GLOBAL=/dev/null']
FLAGS = ['--pull','never','--rm','--init','--network','none','--ipc','private','--cap-drop','ALL',
         '--security-opt=no-new-privileges','--pids-limit','384','--memory','4g','--memory-swap','4g',
         '--cpus','2','--ulimit','nofile=4096:4096','--ulimit','core=0:0','--workdir','/testbed',
         '--tmpfs','/tmp:rw,nosuid,nodev,size=1g','--log-driver','none']
BASH = ['/bin/bash','--noprofile','--norc','-c']

def checked(item):
    b=TASKS.read_bytes()
    if sha256(b).hexdigest()!=LOCK:
        raise RuntimeError('task manifest drift')
    rows=[r for r in json.loads(b) if r['task']==item['task']]
    if len(rows)!=1 or any(rows[0][k]!=item[k] for k in ('image_id','commit','workdir')):
        raise ValueError('unknown task or changed image/commit')
    return rows[0]

def docker(args, timeout=60, check=True, **kwargs):
    p=sp.run(['docker',*args],timeout=timeout,stdout=sp.PIPE,stderr=sp.PIPE,**kwargs)
    if check and p.returncode:
        raise RuntimeError('docker %s failed (%s): %s' % (args[0],p.returncode,p.stderr.decode(errors='replace')[-460:]))
    return p

class World:
    def __init__(self, item, label):
        self.item=checked(item)
        self.label=sha256(str(label).encode()).hexdigest()[:14]
        self.name='mot-cl-solve-'+uuid.uuid4().hex
        self.cid=None
    def __enter__(self):
        if self.cid:raise RuntimeError('world already active')
        args=['run','-d',*FLAGS,'--name',self.name,'--label','motivation.classic='+self.label,
              '--entrypoint','/bin/sleep',self.item['image_id'],'14400']
        try:
            self.cid=docker(args).stdout.decode().strip()
            if not re.fullmatch('[a-f0-9]{64}',self.cid):raise RuntimeError('missing container id')
            # The official environment may leave untracked build output. Clean only
            # this disposable, mount-free clone before an agent sees the repository.
            cmd="""set -eu
test "$PWD" = /testbed
test "$(git rev-parse HEAD)" = "$1"
git diff --no-ext-diff --no-textconv --quiet HEAD -- .
git clean -dffq
test -z "$(git status --porcelain)"
test -x /opt/miniconda3/envs/testbed/bin/python
test -x /usr/bin/timeout"""
            self._exec([*BASH,cmd,'init',self.item['commit']])
            return self
        except BaseException:
            self.close()
            raise
    def _exec(self, args, **kwargs):
        if not self.cid:raise RuntimeError('closed world')
        return docker(['exec','-w','/testbed',self.cid,*CLEAN,*args], **kwargs)
    def step(self, cmd, timeout=80):
        if not isinstance(cmd,str) or not cmd.strip() or '\0' in cmd or len(cmd.encode())>120000:
            return dict(output='Expected a non-empty shell command of at most 120000 bytes.',returncode=2)
        duration=max(1,min(int(timeout),3600))
        # timeout, output bound and command execution are all inside the container.
        script="""source /opt/miniconda3/bin/activate testbed || exit 125
/usr/bin/timeout -k 3s "$1" /bin/bash --noprofile --norc -c "$2" 2>&1 | {
  /usr/bin/head -c 98305
  /bin/cat >/dev/null
}
exit "${PIPESTATUS[0]}" """
        result=self._exec([*BASH,script,'step',str(duration),cmd],timeout=duration+20,check=False)
        if result.stderr and (result.returncode in (125,126,127) or b'Error response from daemon' in result.stderr):
            raise RuntimeError('container execution failed: '+result.stderr.decode(errors='replace')[:300])
        data=result.stdout+result.stderr
        output=data[:98304].decode('utf-8','replace')
        if len(data)>98304:output+='\n[truncated]'
        if result.returncode in (124,137):output+='\n[command timed out or killed]'
        return dict(output=output,returncode=result.returncode)
    def patch(self):
        # Use an independent index starting at the frozen base, including
        # staged/unstaged, new files and changes committed inside this branch.
        script="""set -euo pipefail
export GIT_INDEX_FILE=/tmp/index-$2
git read-tree "$1"
git add -A -- .
git diff --cached --full-index --binary --no-ext-diff --no-textconv --no-renames "$1" -- . | {
  /usr/bin/head -c 8388609
  /bin/cat >/dev/null
}"""
        data=self._exec([*BASH,script,'patch',self.item['commit'],uuid.uuid4().hex],timeout=100).stdout
        if len(data)>LIMIT:raise ValueError('submitted patch over 8 MiB')
        return data.decode('utf-8','strict')
    def close(self):
        if self.cid and re.fullmatch('[a-f0-9]{64}',self.cid):
            p=docker(['stop','-t','3',self.cid],timeout=30,check=False)
            if p.returncode and b'No such container' not in p.stderr:
                raise RuntimeError('failed to stop own solve container: '+self.name)
            self.cid=None
    def __exit__(self,*_):
        self.close()

def grade(item,patch,directory):
    row=checked(item)
    try:
        from evaluator.official import assess
    except ImportError:
        return dict(score=None,status='ungraded',reason='isolated official verifier pending')
    return assess(row,patch,Path(directory))

