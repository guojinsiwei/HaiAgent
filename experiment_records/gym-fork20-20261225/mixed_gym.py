"""Restore a sealed SWE-Gym worktree and grade in the native, separate verifier."""
import hashlib
import importlib
import json
import re
import subprocess
import sys
import threading
from pathlib import Path


BASE = Path('/EXAMPLE_WORKSPACE')
V = BASE / 'dv4-original-25-20261219/runtime-d5ce0fbb36ecb30ca80a'
R9 = BASE / 'delta-r9-20261216'
PARQUET = R9 / 'assets/swegym.parquet'
MASK = '/opt/miniconda3/pkgs:ro,nosuid,nodev,noexec,size=1m'
_lock = threading.Lock()
_adapter = None


def require(ok, message):
    if not ok:
        raise RuntimeError('SWE-Gym fork: ' + message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def save(path, record):
    with path.open('x', encoding='utf-8') as f:
        json.dump(record, f, sort_keys=True)


def adapter():
    """Use the same module as the frozen reviewer. Install the original R9 grading fixes once."""
    global _adapter
    with _lock:
        if _adapter is not None:
            return _adapter
        pins = {
            V/'delta2_evo/datasets/host.py': '5352512c4ba08e02338f7b2057e785c3ebb3a6de0ecec29d4e7bb7b7fa939d34',
            V/'delta2_evo/datasets/build.py': 'f85712009bb64ad23ed0720b0c452d751b65aea563db62cff6afc5fa9f25b938',
            V/'delta2_evo/datasets/grading.py': '48da7e63234d88eb688ea51b93c604c7a76686b135bf665a1f149772208e6908',
            V/'delta2_evo/datasets/grade_audit.py': 'dbb35130db855fd8a6bf4bea41cdc5e1439b7ce6f6e5bdaf0287616d83bc6b24',
            V/'delta2_evo/deployment/launch.py': '3cd0422880b7c424660a9e797cc199df6d68193ede871fe02b3efbbed45e8b44',
            V/'delta2_evo/deployment/continue.py': 'b5dd4146b6310060cbfe8d693ee61d401f41afec26c71fbe3d19e6cfb18f1125',
            V/'delta2_evo/deployment/prep.gitconfig': '4814cf2a5c49b58af753f7e9f6c2c077ac21f9aeb1d648770819ac2e467b9b4f',
            R9/'grade_fix.py': '21049a64c7dcd265db43aa58346d02c7e10b67ba26d5620286ac612bce72b6bc',
            R9/'grade_extra.py': 'b5cea43c1e46de341cf48c8c51cfb44eac4f4a6fe8d0d5458f01e76eeaf6b969',
            R9/'trace_compat.py': 'bf1a05489368250108e84d3faed4ac94789525ad0a1ebbcf3cd96dd874df2eaa',
            R9/'gym_ready.json': '6d57d86f27d2b29255a2e4e4518dbf5213dd32825f0ac97fc1bd7355415b3eeb',
        }
        for path, pin in pins.items():
            require(sha(path.read_bytes()) == pin, 'dependency drift ' + path.name)
        if str(V) not in sys.path:
            sys.path.append(str(V))
        from delta2_evo.datasets import host, grading
        from delta2_evo.deployment import launch
        prep = importlib.import_module('delta2_evo.deployment.continue')
        # Both runtimes ship these modules. Only R9 has the source training
        # registry used by grade_extra to validate the affected Hydra images.
        sys.path.insert(0, str(R9))
        try:
            import grade_fix, grade_extra
        finally:
            sys.path.remove(str(R9))
        for module in (host, grading, launch, prep, grade_fix, grade_extra):
            require(Path(module.__file__).resolve() in pins, 'incorrect import ' + module.__name__)
        launch.install_prebuilt()
        prep.install_prep()
        grade_fix.install()
        grade_extra.install()
        # Preserve the frozen client, resource limits and verdict checks. Block
        # external networking in the independent grading container as well.
        create = grading.GraderClient.create

        def isolated_grade(self, **kw):
            kw['network_mode'] = 'none'
            return create(self, **kw)

        grading.GraderClient.create = isolated_grade
        _adapter = host
        return host


def snapshot(pt):
    file = Path(pt['snapshot'])
    require(file.is_file() and not file.is_symlink(), 'missing snapshot')
    patch = file.read_bytes()
    require(sha(patch) == pt['restore_sha'], 'snapshot drift')
    return patch


def boot(pt):
    h = adapter()
    task = pt['task']
    require(pt['benchmark'] == 'swegym' and pt['source']['score'] == 0 and
            re.fullmatch(r'[A-Za-z0-9_.-]+__[A-Za-z0-9_.-]+-\d+', task) and
            re.fullmatch(r'[a-f0-9]{40}', pt['initial_sha']), 'wrong task or original score')
    registered, = [r for r in json.loads((R9/'gym_ready.json').read_bytes()) if r['task'] == task]
    tag = 'sweb.eval.x86_64.' + task.lower() + ':latest'
    public = 'xingyaoww/sweb.eval.x86_64.' + task.lower().replace('__', '_s_') + ':latest'
    image = pt['image']
    require(registered['image_id'] == image == h.image_id(tag) == h.image_id(public), 'unregistered image')
    identity = h.digest([task, image, h.SWE_SHA, h.FORK])
    require(pt['source_sha'] == identity, 'historical environment drift')
    snapshot(pt)
    return identity


def restore(h, pt, work):
    """Apply only the saved Git patch, without replaying model commands."""
    script = """
        cd /work
        export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
        test "$(git rev-parse HEAD^{tree})" = "$1"
        test "$(git rev-list --count HEAD)" = 1
        if [ "$2" != 0 ]; then
            git -c core.hooksPath=/dev/null apply --index --whitespace=nowarn -
            git diff --cached --quiet HEAD -- EVO_TASK.md
            git write-tree
            git read-tree HEAD
        else
            git rev-parse HEAD^{tree}
        fi
    """
    patch = snapshot(pt)
    cmd = ['docker', 'run', '--rm', '--pull', 'never', '--network', 'none', '-i',
           *h.isolated(), *h.bind(work, '/work', False), pt['image'],
           'bash', '-euc', script, 'restore', pt['initial_sha'], str(len(patch))]
    p = subprocess.run(cmd, input=patch, capture_output=True, timeout=120)
    tree = p.stdout.decode().strip()
    require(p.returncode == 0 and re.fullmatch('[0-9a-f]{40}', tree), 'git restore or base tree failed')
    require(pt.get('worktree_sha', tree) == tree, 'workspace changed')
    return tree


def evaluate(pt, job, d, solve, offline, prior):
    task = pt['task']
    require(job['task'] == task and job['benchmark'] == 'swegym', 'job mismatch')
    expected = boot(pt)
    h = adapter()
    audit, scratch = d.resolve()/'audit', d.resolve()/'scratch'
    require(not (audit/'official.json').exists() and not scratch.exists(), 'attempt already used')
    audit.mkdir(mode=0o700, parents=True, exist_ok=True)
    scratch.mkdir(mode=0o700)
    work, ref = scratch/'work', scratch/'ref'
    checkpoint = {}

    def verify(spec):
        args = spec['dockerArgs']
        require(not checkpoint and spec['image'] == pt['image'] and spec['workspace'] == '/testbed'
                and args == [*h.isolated(), '--network', 'none', *h.bind(work, '/testbed', False),
                             *h.bind(ref/'index', '/opt/evo-base'), '-w', '/testbed']
                and spec['environment']['KZ_APPWORLD'] == '0'
                and spec['environment']['DELTA2_TASK_ID'] == task, 'unexpected solver bindings')
        instruction = work/'EVO_TASK.md'
        require(not instruction.is_symlink() and instruction.read_bytes().decode() == pt['instruction'],
                'public instruction mismatch')
        tree = restore(h, pt, work)
        args[-2:-2] = ['--tmpfs', MASK]
        checkpoint.update(point=pt['id'], base=pt['initial_sha'], source=pt['restore_sha'],
                          public_state=tree, image=pt['image'], cache_masked=True, network='none')
        save(audit/'restored.json', checkpoint)
        require(solve(spec) is True, 'solver did not return a final state')
        return True

    environment, score = h.swegym(task, job, scratch, verify, PARQUET)
    meta = json.loads((scratch/'grader.json').read_bytes())
    report = json.loads((scratch/'report.json').read_bytes())
    require(checkpoint and expected == environment and meta.get('verified') is True
            and not meta.get('diagnostic') and not meta.get('issues') and meta['task'] == task.lower()
            and h.gym_score(task, report) == score, 'unverified evaluation')
    counts = {k: [len(r.get('success', [])), len(r.get('failure', []))]
              for k, r in report[task.lower()]['tests_status'].items()
              if k in ('FAIL_TO_PASS', 'PASS_TO_PASS')}
    require(sum(counts['FAIL_TO_PASS']) > 0, 'no target tests')
    patch = sha((scratch/'model.patch').read_bytes())
    save(audit/'official.json', dict(id='swegym:'+task, score=score, image_id=pt['image'],
         initial_sha=pt['initial_sha'], source_sha=expected, environment=environment,
         point=pt['id'], tests=counts, prior=prior, offline=offline, grade_id=meta['run'],
         restore_sha=pt['restore_sha'], public_state=checkpoint['public_state'], patch_sha256=patch,
         report_sha256=sha((scratch/'report.json').read_bytes())))
    if offline and not prior:
        require(score == 0 and (not pt.get('prior_patch_sha') or pt['prior_patch_sha'] == patch),
                'smoke modified the starting score or patch')
    return score


def grade_point(pt, d):
    """Fresh native grade with no model or historical tool execution."""
    job = dict(task=pt['task'], benchmark='swegym', experiment=pt['id'])
    return evaluate(pt, job, Path(d), lambda spec: True, True, True)


def run(pt, job, d, solve, offline):
    return evaluate(pt, job, Path(d), solve, offline, False)
