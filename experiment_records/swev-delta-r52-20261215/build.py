"""Build the R5.2-only launcher from the pinned single-arm adapter."""
import argparse
import hashlib
import importlib.util
import inspect
import io
import json
from pathlib import Path
import sys
import tarfile

HERE = Path(__file__).resolve().parent
R51 = HERE.parent/'swev-delta-r51-20261215'
R51_BUILD = '2f78825f228fc6f1a9918ed051ac2da0f3031242076de019c43474131c29b29f'
R51_SOURCE = '398c0d16a84a232739d6fdb31d6f0c918482d2d99d1795c560dde3a4dcdccff6'
STREAM = '2636a89ba7c932b81ddab50618a0902fdfd83e679a5ba1f94ade41c137a78223'


def load(name, path, expected):
    if hashlib.sha256(path.read_text(encoding='utf8').encode()).hexdigest() != expected:
        raise ValueError('launcher changed: ' + path.name)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def overlay(name, text, expected):
    """Patch only the private transport. The original worker hash still covers the shared stream."""
    changes = {
        'pair_solver.py': (
            ("    (infra/'pair-responses.mjs').write_text(responses)",
             "    stream = checked(ROOT/'pair-stream.mjs', '" + expected + "')\n"
             "    if responses.count(\"from './stream.mjs'\") != 1: raise ValueError('stream import drift')\n"
             "    (infra/'pair-stream.mjs').write_bytes(stream.encode())\n"
             "    responses = responses.replace(\"from './stream.mjs'\", \"from './pair-stream.mjs'\")\n"
             "    field = 'tool_issue:result?.toolIssue??undefined,'\n"
             "    if responses.count(field) != 1: raise ValueError('tool issue logging drift')\n"
             "    responses = responses.replace(field, field + ' tool_alignment:result?.alignment??undefined,')\n"
             "    (infra/'pair-responses.mjs').write_bytes(responses.encode())"),),
        'pair-loader.mjs': (
            ("guard:hash(new URL('../infra/pair-responses.mjs',import.meta.url))",
             "guard:hash(new URL('../infra/pair-responses.mjs',import.meta.url)),\n"
             "    stream:hash(new URL('../infra/pair-stream.mjs',import.meta.url))"),),
        'run.py': (("files=['compare.py'", "files=['pair-stream.mjs','compare.py'"),),
        'pair_probe.py': (("if (pin['source']!=job['source']",
                           "if (pin.get('stream')!='" + expected + "' or pin['source']!=job['source']"),),
    }
    for old, new in changes.get(name, ()):
        if text.count(old) != 1:
            raise ValueError('transport overlay mismatch: ' + name)
        text = text.replace(old, new)
    if name.endswith('.py'):
        compile(text, name, 'exec')
    return text


def launcher(previous, stream_hash):
    text = previous.launcher().replace('R5.1', 'R5.2').replace('r51', 'r52')
    head, main = text.split("if __name__ == '__main__':")
    text = head + inspect.getsource(overlay) + f"""

base_adapt = adapt
def adapt(name, original, pin):
    return overlay(name, base_adapt(name, original, pin), '{stream_hash}')


if __name__ == '__main__':
    if sha(ROOT/'pair-stream.mjs') != '{stream_hash}':
        raise ValueError('transport source mismatch')
""" + main
    compile(text, 'prepare_r52.py', 'exec')
    return text


def pack(src, transport, output=HERE):
    sys.dont_write_bytecode = True
    previous = load('build_r51', R51/'build.py', R51_BUILD)
    base = load('prepare_r5', previous.R5/'prepare_r5.py', previous.R5_LAUNCHER)
    stream = (transport/'pair-stream.mjs').read_bytes()
    stream_hash = hashlib.sha256(stream).hexdigest()
    if stream_hash != STREAM:
        raise ValueError('expected the same transport fix as R5.1 pylint-7080')
    text = launcher(previous, stream_hash)
    # Use the actual generated launcher for local source and adapter checks.
    ns = dict(__file__=str(HERE/'prepare_r52.py'), __name__='prepare_r52')
    exec(compile(text, 'prepare_r52.py', 'exec'), ns)
    pin = ns['manifest'](src)
    if pin['source'] in (previous.R5_SOURCE, R51_SOURCE, base.DELTA):
        raise ValueError('unchanged source cannot be labeled R5.2')
    parent = HERE.parent/'swev-delta-r43-20261215'
    original = base.modules(parent/'frozen_delta')
    if base.digest(original) != base.DELTA or not original.keys() <= pin['files'].keys():
        raise ValueError('incomplete candidate or incorrect Delta source')
    for name in ('env_pair.py', 'run.py', 'pair_solver.py', 'pair-loader.mjs', 'pair_probe.py'):
        ns['adapt'](name, (parent/name).read_text(encoding='utf8'), pin)
    target = output/('r52-' + pin['source'][:12] + '.tar.gz')
    extra = {'r52.json': json.dumps(pin, indent=2).encode(), 'prepare_r52.py': text.encode(),
             'compare.py': (HERE/'compare.py').read_bytes(), 'pair-stream.mjs': stream}
    compile(extra['compare.py'], 'compare.py', 'exec')
    with tarfile.open(target, 'w:gz') as archive:
        for name in pin['files']:
            archive.add(src/name, 'frozen_delta/'+name)
        for name, body in extra.items():
            info = tarfile.TarInfo(name)
            info.size = len(body)
            archive.addfile(info, io.BytesIO(body))
    print(target.name, 'bundle SHA256', base.sha(target), 'source', pin['source'],
          len(pin['files']), 'transport', stream_hash)
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('--transport', type=Path, required=True, help='directory containing pair-stream.mjs')
    args = parser.parse_args()
    pack(args.source.resolve(strict=True), args.transport.resolve(strict=True))
