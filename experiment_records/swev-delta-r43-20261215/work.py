"""Prepare a public SWE-Verified worktree. A grader never shares the solver filesystem."""
from env_pair import *
from delta2_evo.deployment import reviewer
from delta2_evo.datasets.host import invoke
import pair_solver, shutil

def prepare(row,root):
    if row!=materialize(row):raise RuntimeError('changed materials')
    work,ref=root/'work',root/'ref'
    work.mkdir();ref.mkdir()
    # Retain installed, untracked package metadata needed by editable installs.
    # Only the clean working tree is visible. The original history stays outside.
    cmd=r"""
      set -o pipefail
      export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/tmp/clean.gitconfig
      git config --global --add safe.directory /testbed
      cd /testbed
      git rev-parse HEAD
      git diff --quiet HEAD -- .
      git ls-files -z >/tmp/original
      tar --exclude='./.git' --exclude='__pycache__' --exclude='*.pyc' -cf - . | tar --no-same-owner -xf - -C /work
      cd /work
      git init -q
      xargs -0 git --literal-pathspecs add -f -- </tmp/original
      export GIT_AUTHOR_DATE=2000-01-01T00:00:00Z GIT_COMMITTER_DATE=2000-01-01T00:00:00Z
      git -c user.name=Experiment -c user.email=runner@example.invalid commit -qm base
      git rev-parse HEAD^{tree}
      git -C /testbed rev-parse HEAD^{tree}
      cp -r .git /ref/index
      git ls-files --others --exclude-standard -z >/ref/untracked
    """
    p=container(row,[*isolated(),*bind(work,'/work',False),*bind(ref,'/ref',False)],cmd)
    (root/'prepare.log').write_bytes(p.stdout)
    hashes=re.findall(rb'^[a-f0-9]{40}$',p.stdout,re.M)
    if p.returncode or len(hashes)!=3 or hashes[-2]!=hashes[-1]:raise RuntimeError('public tree mismatch or preparation error')
    with (work/'EVO_TASK.md').open('xb') as fp:fp.write((public(row)/'instruction.md').read_bytes())
    if sha(work/'EVO_TASK.md')!=row['files']['instruction.md']:raise ValueError('public task changed')
    identity=dict(image=row['image'],commit=hashes[0].decode(),tree=hashes[-1].decode(),task=sha(work/'EVO_TASK.md'))
    save(root/'checkout.json',identity)
    return identity

def extract(row,root):
    cmd=r"""
      cd /work
      export GIT_DIR=/ref/index GIT_WORK_TREE=/work GIT_CONFIG_NOSYSTEM=1
      git -c core.hooksPath=/dev/null add -A -- . ':!EVO_TASK.md'
      git diff --cached --binary --no-ext-diff --no-textconv HEAD
    """
    p=container(row,[*isolated(),*bind(root/'work','/work'),*bind(root/'ref','/ref',False)],cmd)
    if p.returncode:raise RuntimeError('cannot extract changes')
    with (root/'model.patch').open('xb') as fp:fp.write(p.stdout)
    return p.stdout

def dispatch(row,root,job,call):
    return invoke(call,job,row['image'],['--network','none','--cpus','1','--memory','4g',
        *bind(root/'work','/testbed',False),*bind(root/'ref/index','/opt/evo-base')],'/testbed')

def check(row):
    root=ROOT/'prep'/row['task']
    root.mkdir(parents=True)
    try:
        pin=prepare(row,root)
        module=row['task'].split('__')[1].split('-')[0]
        def check_in_image(spec):
            src=spec['workspace']
            cmd=f"""python -B -c "import {module} as pkg; import os,tempfile;print(pkg.__file__);assert os.path.realpath(pkg.__file__).startswith('/testbed/');assert tempfile.TemporaryFile()" """
            result=reviewer.execute(spec,src,cmd)
            save(root/'import.json',result)
            if result['code']!=0:raise RuntimeError('import failed')
            return True
        dispatch(row,root,pair_solver.job_for('0'*64,row['task'],'delta'),check_in_image)
        delta=extract(row,root)
        if delta:raise RuntimeError('nonempty patch from unmodified checkout')
        save(root/'ok.json',pin)
        print('ready',row['task'],flush=True)
    except Exception as error:
        print('failed',row['task'],str(error)[:250],flush=True)
        save(root/'error.json',{'error':str(error)[:250]})

if __name__=='__main__':
    os.umask(0o077)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(check,[r for r in READ(ROOT/'environments.json') if not (ROOT/'prep'/r['task']).exists()]))
