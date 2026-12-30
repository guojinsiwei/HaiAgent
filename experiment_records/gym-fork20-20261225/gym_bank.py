"""Freeze MiniLM matches locally. Verify the index and load six frozen memories on example-host."""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import uuid

B = Path(__file__).resolve().parent
OLD = B.parent if B.parent.name == 'motivation-classics-20261220' else B.parent/'motivation-classics-20261220'
INDEX = B/'retrieval'
ENGINE = 'f90d9cdcdb31e508d145babb99338345fdace91b9576fc6ac9180cd3f2694fbc'
TASKS = '3fe2afb1964d472bfc1ce88be1faa991a8cce5b68d3ce759f28d874bed8e6e28'
PAIRS = 'f79c285a49787ba228a45e9cc2c08e668d1a9372d53055c862ef3a43608c662a'
PLAN = 'cc258a7acf6fbeea19b41ab8de1066ece5c758fbc0b1d577c279f22fde8357ed'
MEMORY_LOCK = 'e93dc1422270996e3edaba66f93aba524b2f375b68b6cd74c717b45cb38c7d49'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def serial(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()


def require(ok, why):
    if not ok:
        raise ValueError(why)


def read(p, digest=None):
    raw = p.read_bytes()
    require(not digest or sha(raw) == digest, 'file changed: '+p.name)
    return json.loads(raw)


def engine(script):
    require(not sys.flags.optimize, 'run without -O')
    require(sha(script.read_text(encoding='utf-8').encode()) == ENGINE, 'MiniLM retrieval source changed')
    spec = importlib.util.spec_from_file_location('frozen_retrieval', script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def manifest(pts):
    old = read(OLD/'data/tasks.json', TASKS)
    source = [r for r in old if r['role'] == 'source']
    targets = [dict(task=p['task'], role='target', goal=p['instruction']) for p in pts]
    require(len(source) == 6 and targets, 'empty or missing split')
    require(all(isinstance(v, str) and v.strip() for r in targets for v in (r['task'], r['goal'])), 'missing instruction')
    targets.sort(key=lambda x: x['task'])
    data = source + targets
    require(len({r['task'].split(':')[-1] for r in data}) == len(data), 'duplicate task or memory leakage')
    source_text = {' '.join(r['goal'].split()) for r in source}
    require(not any(' '.join(r['goal'].split()) in source_text for r in targets), 'same instruction as memory source')
    return data


def verify(pts, root=INDEX):
    data = manifest(pts)
    prior = read(OLD/'retrieval/pairs.json', PAIRS)
    mod = engine(root/'retrieval.py')
    mod.TASKS = root/'tasks.json'
    require(read(mod.TASKS) == data, 'retrieval targets changed')
    meta = read(root/'metadata.json')
    require(Path(meta['log']).name == meta['log'] and meta['log'].startswith('calls-'), 'invalid calls path')
    require(meta['experiment'] == B.name and meta['model']['weight_sha256'] == mod.FILES['model.onnx']
            and meta['model']['loaded_model'] == mod.MODEL and meta['model']['backend_fingerprint'], 'encoder drift')
    with contextlib.redirect_stdout(io.StringIO()):
        mod.verify(data)
    pairs = read(root/'pairs.json')
    require(all(t not in prior or src == prior[t] for t, src in pairs.items()), 'old retrieval changed')
    return data, meta


def prepare(pts):
    """Local CPU only. Export vectors and receipts, never the encoder weights or the memories."""
    if INDEX.exists():
        return verify(pts)
    data = manifest(pts)
    src = OLD/'retrieval/retrieval.py'
    mod = engine(src)
    mod.verify(mod.load_tasks())
    tmp = B/('.retrieval-'+uuid.uuid4().hex)
    tmp.mkdir(mode=0o700)
    (tmp/'retrieval.py').write_bytes(src.read_bytes())
    mod.ROOT = tmp
    mod.TASKS = tmp/'tasks.json'
    mod.write('tasks.json', data)
    mod.build(data)
    result = verify(pts, tmp)
    require(not INDEX.exists(), 'retrieval already frozen')
    tmp.rename(INDEX)
    return result


def build(pts):
    """Return two task-keyed dictionaries (memory text, retrieval evidence). No writes or API calls."""
    data, meta = verify(pts)
    bank = OLD/'bank'
    frozen = read(bank/'frozen.json', MEMORY_LOCK)['record']
    sources = {d['task'] for d in data if d['role'] == 'source'}
    require(frozen['plan'] == PLAN and set(frozen['items']) == sources
            and frozen['retrieval'] == sha(serial(read(OLD/'retrieval/pairs.json', PAIRS))), 'bank identity')
    texts = {}
    for src in sources:
        row = read(bank/src/'memory.json')
        require(sha(serial(row)) == frozen['items'][src] and row['task'] == src and row['plan'] == PLAN
                and isinstance(row['items'], list) and all(isinstance(x, str) and x.strip() for x in row['items'])
                and 1 <= len(row['items']) <= 3, 'changed source memory')
        texts[src] = '\n\n'.join(row['items'])
    memory, evidence = {}, {}
    index_sha = sha((INDEX/'metadata.json').read_bytes())
    for d in data:
        if d['role'] != 'target':
            continue
        task = d['task']
        hit = meta['rankings'][task][0]
        source = hit['source']
        memory[task] = texts[source]
        require('/opt/miniconda3/pkgs' not in memory[task], 'cache leak')
        evidence[task] = dict(source=source, sha=sha(memory[task].encode()), cosine=hit['cosine'],
                              goal_sha=sha(d['goal'].encode()), index_sha=index_sha, memory_lock=MEMORY_LOCK)
    return memory, evidence


if __name__ == '__main__':
    os.umask(0o077)
    if sys.argv[1:] not in (['prepare'], ['verify'], ['check']):
        raise SystemExit('python -B gym_bank.py prepare|verify|check')
    pts = read(B/'targets.json')
    if sys.argv[1:] == ['check']:
        _, proof = build(pts)
        print(json.dumps(proof, sort_keys=True))
    else:
        _, meta = (prepare if sys.argv[1:] == ['prepare'] else verify)(pts)
        print('verified', len(meta['rankings']), 'targets, 6 sources, metadata', sha((INDEX/'metadata.json').read_bytes()))
