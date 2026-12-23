"""SWE-Verified adapter. A per-attempt transport overlay, untouched plugin trees."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import types
from delta2_evo.datasets.build import digest
from delta2_evo.datasets.host import bind
from delta2_evo.deployment import launch

ROOT = Path(__file__).resolve().parent
EVO = ROOT/'delta2_evo'
SOURCES = {'delta': '5e342ae55aae10e97072474955bff3b8477b6f23769db232f3a8515978853bb6',
           'r43': 'b96aafad045c2c2ae5173e6f2e78eba7503620e9c24b4d0e3f51e58d292a3f64'}
WORKER = '4dc09f1a6eda529353b5040dc6f4d1c88050ee1c6fabab85d53fb787711bf647'


def job_for(experiment, task, arm):
    if (not re.fullmatch('[a-f0-9]{64}', experiment) or arm not in SOURCES or
            not re.fullmatch(r'[a-zA-Z0-9._-]+__[a-zA-Z0-9._-]+-\d+', task)):
        raise ValueError('invalid experiment, task or arm')
    key = 'sweverified:' + task
    policy = dict(version=1, rules={})
    return dict(id=digest([experiment, key, arm]), task=key, benchmark='sweverified',
                arm=arm, experiment=experiment, source=SOURCES[arm], workerId=WORKER,
                policy=policy, policyId=digest(policy))


def checked(path, sha):
    data=path.read_bytes()
    if hashlib.sha256(data).hexdigest()!=sha:
        raise RuntimeError('adapter input changed: '+str(path))
    return data.decode()


def prepare_files(job, tmp):
    """One private overlay directory per process, with no credentials or mutable shared state."""
    frozen = job['arm']=='delta'
    source = ROOT/'frozen_delta' if frozen else EVO/'src'
    files = sorted(source.glob('*.mjs'))
    sums = {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    if digest(sums if frozen else list(sums.items())) != job['source']:
        raise RuntimeError('source mismatch for '+job['arm'])
    host=tmp/'host'
    infra=tmp/'infra'
    host.mkdir()
    infra.mkdir()
    solver=checked(EVO/'host/solver.mjs','352cfeeda11e71613bff69cc7a895f71c536e24521c61c91c8dbd7294062b384')
    worker=checked(EVO/'deployment/worker.mjs','a0c9cb96b0220b800aa0e837b42c750673f8969e2a9db70ec83c1616c6816c46')
    responses=checked(EVO/'infra/responses.mjs','534f938a0d0ea0aba1f60af3361a3701d3a1d0e3f4a8ba9663d248659dddfe05')
    # Use exactly the same SDK adapter and metered request hooks for both arms.
    # The original study-only entry accepts SWE-Gym parent jobs, so replace only
    # that binding with the two-arm loader and keep its byte-exact input for workerId.
    body=solver.split('export async function installSolver(',1)[0]
    prelude='\n'.join(line for line in body.splitlines() if "from '../src/" not in line)
    prelude=prelude.replace('../infra/responses.mjs','../infra/pair-responses.mjs')
    (host/'transport.mjs').write_text(prelude+'\nexport {registerTransport};\n')
    shutil.copyfile(EVO/'host/solver.mjs',host/'solver.mjs')
    shutil.copyfile(ROOT/'pair-loader.mjs',host/'pair-loader.mjs')
    shutil.copyfile(EVO/'src/review-client.mjs',host/'review-client.mjs')
    (tmp/'worker.mjs').write_text(worker.replace('../host/solver.mjs','../host/pair-loader.mjs'))
    if frozen:
        # The parent study prohibits Monitor. Only the historical Delta arm has one.
        responses=responses.replace("ctx.role === 'monitor' ||","(ctx.role === 'monitor' && arm !== 'delta') ||")
    shutil.copyfile(EVO/'infra/responses.mjs',infra/'responses.mjs')
    (infra/'pair-responses.mjs').write_text(responses)
    shutil.copyfile(EVO/'infra/stream.mjs',infra/'stream.mjs')
    (tmp/'policy.json').write_text(json.dumps(job['policy']))
    return {EVO/'host':host,EVO/'src':source,EVO/'infra':infra,EVO/'deployment/worker.mjs':tmp/'worker.mjs'}


def _run(*,job,spec,directory,offline,gate):
    if Path.cwd()!=ROOT or launch.ROOT!=ROOT or job!=job_for(job['experiment'],job['task'].split(':',1)[1],job['arm']):
        raise ValueError('wrong experiment root or modified job')
    args=spec['dockerArgs']
    if (spec['workspace']!='/testbed' or args.count('--network')!=1 or
            args[args.index('--network')+1]!='none' or not re.fullmatch('sha256:[a-f0-9]{64}',spec['image'])):
        raise ValueError('expected an isolated image-pinned SWE-Verified task')
    directory=Path(directory).resolve()
    if not directory.is_dir() or any(directory.glob('pair-*.json')):
        raise ValueError('fresh per-attempt audit directory required')
    with tempfile.TemporaryDirectory(prefix='.pair-loader-',dir=ROOT) as name:
        tmp=Path(name)
        overrides=prepare_files(job,tmp)
        def bind_selected(src,dst,read_only=True):
            return bind(overrides.get(src,src),dst,read_only)
        # Keep the original launcher, gate, native reviewer, deadline and postconditions.
        # Copy its globals dictionary to isolate the selected mounts between worker threads.
        original=launch.solve
        run=types.FunctionType(original.__code__,dict(original.__globals__,bind=bind_selected,gate=gate))
        run.__kwdefaults__=original.__kwdefaults__
        result=run(job=job,spec=spec,directory=directory,evo_policy=tmp/'policy.json',offline=offline)
    if result is not True or not (directory/'pair-identity.json').is_file():
        raise RuntimeError('paired solver failed to load')
    return True


def solve(*,job,spec,directory,offline=False):
    """Pass spec from delta2_evo.datasets.host.invoke with workspace /testbed."""
    directory=Path(directory).resolve()
    _run(job=job,spec=spec,directory=directory,offline=offline,gate=launch.gate)
    if not offline:
        subprocess.run([str(ROOT/'assets/node/bin/node'),str(ROOT/'pair-check.mjs'),str(directory),
                        job['experiment'],job['task'],job['arm'],job['source']],check=True,timeout=90)
    return True
