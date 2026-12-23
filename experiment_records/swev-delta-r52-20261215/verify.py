"""Exercise the generated adapter and compare the two private transport files offline."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

from build import HERE, STREAM, pack

WORKSPACE = HERE.parents[1]
PARENT = HERE.parent/'swev-delta-r43-20261215'
RETRY = HERE.parent/'swev-delta-r51-7080-20261215'


def verify(folder, source):
    if source is None:
        source = folder/'fixture'
        shutil.copytree(WORKSPACE/'Delta_R51'/'src',source)
        try:
            pack(source, RETRY, folder)
        except ValueError as error:
            assert 'unchanged source' in str(error)
        else:
            raise AssertionError('R5.1 was accepted under a new label')
        (source/'fixture-only.mjs').write_text('// offline adapter fixture')
    bundle = pack(source, RETRY, folder)
    with tarfile.open(bundle) as archive:
        archive.extractall(folder, filter='data')
    env = dict(__name__='check', __file__=str(folder/'prepare_r52.py'))
    exec((folder/'prepare_r52.py').read_bytes(), env)
    pin = env['read'](folder/'r52.json')
    assert pin == env['manifest'](folder/'frozen_delta') and pin['name']=='R5.2'
    for name in ('pair_solver.py','run.py','pair-loader.mjs','pair_probe.py'):
        body = env['adapt'](name, (PARENT/name).read_text(encoding='utf8'), pin)
        (folder/name).write_bytes(body.encode())
    run = (folder/'run.py').read_text(encoding='utf8')
    assert "ARMS=('delta',)" in run and 'slots=4,api_slots=4,per_arm=4' in run
    assert "files=['pair-stream.mjs','compare.py','r52.json'" in run
    assert "generation='R5.2'" in run and 'attempt_limit=1' in run
    solver = (folder/'pair_solver.py').read_text(encoding='utf8')
    overlay = dict(ROOT=folder, EVO=WORKSPACE/'delta2_evo', digest=env['digest'],
                   shutil=shutil, hashlib=hashlib, json=json)
    exec(solver[solver.index('def checked('):solver.index('def _run(')], overlay)
    trial = folder/'trial'
    trial.mkdir()
    overlay['prepare_files'](dict(arm='delta',source=pin['source'],policy={}),trial)
    infra = trial/'infra'
    assert env['sha'](infra/'pair-stream.mjs')==STREAM
    assert env['sha'](infra/'stream.mjs')==env['sha'](WORKSPACE/'delta2_evo/infra/stream.mjs')
    expected = dict(__file__=str(RETRY/'prepare_retry.py'), __name__='test')
    exec((RETRY/'prepare_retry.py').read_bytes(), expected)
    source_text = (infra/'responses.mjs').read_text(encoding='utf8').replace(
        "ctx.role === 'monitor' ||", "(ctx.role === 'monitor' && arm !== 'delta') ||")
    assert (infra/'pair-responses.mjs').read_text(encoding='utf8')==expected['adapt_guard'](source_text)
    for path in (infra/'pair-responses.mjs',infra/'pair-stream.mjs',trial/'host'/'pair-loader.mjs'):
        subprocess.run(['node','--check',str(path)],check=True)
    print('R52_ADAPTER_OK',pin['source'],STREAM)


if __name__=='__main__':
    if len(sys.argv)>2 or not __debug__:
        raise SystemExit('verify.py [Delta_R52/src]')
    with tempfile.TemporaryDirectory(dir=HERE) as temp:
        verify(Path(temp),Path(sys.argv[1]).resolve(strict=True) if len(sys.argv)==2 else None)
