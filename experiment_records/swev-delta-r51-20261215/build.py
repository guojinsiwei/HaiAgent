"""Build the R5.1 bundle locally from the locked R5 single-arm launcher."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tarfile


HERE = Path(__file__).resolve().parent
R5 = HERE.parent / 'swev-delta-r5-20261215'
R5_LAUNCHER = '9d6fc118392ee15a1cfa2d6798f5687604d478c38783c5c4155de9dfe8def3a0'
R5_SOURCE = '4e7301367a56077ac6e582c487d2195702e47a6251c28871eb954cb84651a72d'


def launcher():
    original = (R5/'prepare_r5.py').read_text(encoding='utf8')
    if hashlib.sha256(original.encode()).hexdigest() != R5_LAUNCHER:
        raise ValueError('R5 launcher changed')
    text = original.replace('R5', 'R5.1').replace('r5', 'r51')
    text = text[:text.index('def pack(')] + text[text.index('def adapt('):]
    text = text[:text.index("if __name__")] + """if __name__ == '__main__':
    os.umask(0o077)
    if sys.argv[1:] != ['prepare']:
        raise SystemExit('prepare_r51.py prepare')
    prepare()
"""
    text = text.replace("ROOT == PARENT or (ROOT/'runs').exists()",
                        "ROOT.name != 'swev-delta-r51-20261215' or (ROOT/'runs').exists() or (ROOT/'dispatch.pid').exists()")
    text = text.replace("files=['r51.json'", "files=['compare.py','r51.json'")
    compile(text,'prepare_r51.py','exec')
    return text


def pack(folder):
    # Reuse the exact inventory, digest and source-to-run adapter of the parent.
    text = launcher()
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location('r5_build', R5/'prepare_r5.py')
    base = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(base)
    pin = dict(base.manifest(folder), name='R5.1')
    if pin['source'] in (R5_SOURCE, base.DELTA):
        raise ValueError('unchanged source cannot be labeled R5.1')
    parent = HERE.parent/'swev-delta-r43-20261215'
    original = base.modules(parent/'frozen_delta')
    if base.digest(original) != base.DELTA or not original.keys() <= pin['files'].keys():
        raise ValueError('incomplete candidate or incorrect Delta source')
    for name in ('env_pair.py', 'run.py', 'pair_solver.py', 'pair-loader.mjs', 'pair_probe.py'):
        base.adapt(name, (parent/name).read_text(encoding='utf8'), pin)
    target = HERE / ('r51-' + pin['source'][:12] + '.tar.gz')
    with tarfile.open(target, 'w:gz') as archive:
        for name in pin['files']:
            archive.add(folder/name, 'frozen_delta/'+name)
        for name, body in [('r51.json', json.dumps(pin, indent=2).encode()),
                           ('prepare_r51.py', text.encode()), ('compare.py', (HERE/'compare.py').read_bytes())]:
            info = tarfile.TarInfo(name)
            info.size = len(body)
            archive.addfile(info, io.BytesIO(body))
    print(target.name, 'bundle SHA256', base.sha(target), 'source', pin['source'], len(pin['files']))
    return target


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('build.py Delta_R51/src')
    pack(Path(sys.argv[1]).resolve(strict=True))
