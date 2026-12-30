"""Hide the future package cache from every solve and independent public review."""
import json,shlex
from pathlib import Path
from pinned import require,save
import host

MASK=['--tmpfs','/opt/miniconda3/pkgs:ro,noexec,nosuid,nodev,size=1m']
ENV_PY='/opt/miniconda3/envs/testbed/bin/python'
CHECK="""
import os,json,sys,importlib
from pathlib import Path
name=PACKAGENAME
cache=Path('/opt/miniconda3/pkgs')
assert os.path.ismount(cache) and not any(cache.iterdir())
assert os.statvfs(cache).f_flag & os.ST_RDONLY
for base in [Path('/opt/miniconda3'),*Path('/opt/miniconda3/envs').glob('*'),Path('/usr/local'),Path('/usr')]:
    for n in (['pytest','_pytest'] if name=='pytest' else [name]):
        for pat in ['lib/python*/site-packages/','lib/python*/dist-packages/']:
            assert all(Path('/testbed') in p.resolve().parents for p in base.glob(pat+n+'.py'))
            assert all(Path('/testbed') in p.resolve().parents for p in base.glob(pat+n+'/__init__.py'))
mod=importlib.import_module(name)
f=Path(mod.__file__).resolve()
assert Path('/testbed') in f.parents
print(json.dumps(dict(cache_empty=True,readonly=True,source=str(f),version=getattr(mod,'__version__',None))))
"""
PACKAGES=json.loads((Path(__file__).resolve().parent/'packages.json').read_bytes())
VERSIONS={task:v['source'][1] for task,v in PACKAGES.items()}
def verify(data,task):
    row=json.loads(data.strip().splitlines()[-1])
    source=Path(row['source'])
    require(row['cache_empty'] and row['readonly'] and Path('/testbed') in source.parents and
            [row['source'],row['version']]==PACKAGES[task]['source'],'incorrect checkout '+task+' '+str(row))
    return row

def install():
    base_command=host.checks.command
    require('--tmpfs' in host.FLAGS and MASK[1] not in host.FLAGS and '--network' in host.FLAGS,'wrong host flags')
    # Do not modify the shared flag list imported by the native grader.
    host.FLAGS=[*host.FLAGS,*MASK]
    def masked_command(spec,name,cwd,check):
        args=base_command(spec,name,cwd,check)
        require(args[args.index('--network')+1]=='none' and '--read-only' in args and
                '--entrypoint' in args and spec['workspace']=='/testbed','reviewer isolation')
        idx=args.index('--entrypoint')
        return args[:idx]+MASK+args[idx:]
    host.checks.command=masked_command
    # All checks happen before the original solver clock starts.
    paths=host.mounts
    class Mounts(list):pass
    def mounted(device,ipc):
        args=Mounts(paths(device,ipc))
        args.audit=device.parent
        return args
    host.mounts=mounted
    original=host.NativeFork
    class MaskedFork(original):
        def gettmp(self):
            if not self.user:
                return super().gettmp()
            # Root-owned temp directories may belong to the restored snapshot.
            # Only inspect scratch with the original restore identity. Solver UID is unchanged.
            require(self.user==host.UID,'unexpected verifier identity')
            from env_swe import World
            size=int(World._exec(self,['du','-sb','/tmp']).stdout.split()[0])
            require(size<96*1024*1024,'oversize scratch')
            return World._exec(self,['tar','--sort=name','--format=gnu','-C','/tmp','-cf','-','.']).stdout
        def __enter__(self):
            super().__enter__()
            try:
                audit=self.mounts.audit
                task=self.seed['task']
                require(task in VERSIONS,'unknown task')
                module=PACKAGES[task].get('module',task.split('__')[1].split('-')[0])
                require(all(segment.isidentifier() for segment in module.split('.')),'module name')
                check=CHECK.replace('PACKAGENAME',repr(module))
                cmd=ENV_PY+' -B -c '+shlex.quote(check)
                result=self._exec(['/usr/bin/env','TMPDIR=/dev/shm','HOME=/dev/shm','XDG_CACHE_HOME=/dev/shm',ENV_PY,'-B','-c',check])
                row=dict(solver=verify(result.stdout,task))
                if 'offline' in audit.parts:
                    spec=dict(workspace='/testbed',image=self.seed['image'],dockerArgs=['--network','none','--mount',self.volume])
                    result=host.checks.execute(spec,'/testbed',cmd)
                    require(result['code']==0,'reviewer check failed: '+result['err'][-240:])
                    row['reviewer']=verify(result['out'],task)
                self.verify(self.seed)
                save(audit/'isolation.json',row)
                return self
            except BaseException:
                self.close()
                raise
    host.NativeFork=MaskedFork
