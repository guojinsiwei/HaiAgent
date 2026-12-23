"""Build the unseen AppWorld task plan on the host, without reading private solutions."""
import argparse
import hashlib
import json
import os
from pathlib import Path

from delta2_evo.datasets.build import build, digest
from delta2_evo.datasets.host import APP, image_id

IMAGE = 'sha256:348629f946ca0a77778cb8f7c710e67f5d74bbb11146e3ccd6b1bd6641506f64'
TAG = 'delta2-evo-appworld:20261214'
RUNTIME = {
    'appworld_guard.py': 'c335ad7be0f4581acdd689f066d0e28d2d38a5b4bc643094252b75837eb47d3a',
    'client.py': 'b82706c45123e82c4e9ec2af62055e54a4be7f126dc33e27c2116e4bd9dea9d5',
    'grade.py': 'd8ca537945eb46dfbabef71ffdf30cc8fbf79c0fa28eb170b82e11b0e7db793c',
    'world_server.py': '458a3ee3cb46d0efffa860e854166e20dd8b4aa20b40ae4e015a523e5bc91d48',
}


def tasks(previous=()):
    # Keep the original seed, scenario split and group-balanced ordering. All
    # 12 pilot training IDs were attempted. No pilot validation ID was run.
    rows = [r for r in build(train=None, validation=None)['tasks'] if r['benchmark'] == 'appworld']
    seen = {r['id'] for r in build()['tasks'] if r['benchmark'] == 'appworld' and r['split'] == 'train'}
    seen.update(previous)
    forbidden = {r['group'] for r in rows if r['id'] in seen and r['split'] == 'validation'}
    train = [r for r in rows if r['split'] == 'train' and r['id'] not in seen]
    validation = [r for r in rows if r['split'] == 'validation' and r['group'] not in forbidden][:15]
    if not train or len(validation) != 15:
        raise ValueError('insufficient distinct training or unseen validation scenarios')
    if set(r['group'] for r in train) & set(r['group'] for r in validation):
        raise ValueError('overlapping AppWorld scenarios')
    return {s: [dict(r, image_id=IMAGE) for r in part] for s, part in
            [('train', train), ('validation', validation)]}


def members(data, name):
    lines = (data / 'datasets' / (name + '.txt')).read_text().splitlines()
    return {line.strip().split(':')[0] for line in lines if line.strip()}


def plan(data=Path('assets/assets/data'), history=None):
    data = Path(data).resolve(strict=True)
    if image_id(TAG) != IMAGE or (data / 'version.txt').read_text().strip() != '0.1.0':
        raise ValueError('AppWorld image or data version changed')
    for name, expected in RUNTIME.items():
        if hashlib.sha256((APP / name).read_bytes()).hexdigest() != expected:
            raise ValueError('AppWorld runtime changed: ' + name)
    full = build(train=None, validation=None)
    ids = {r['task'] for r in full['tasks'] if r['benchmark'] == 'appworld'}
    if len(ids) != 90 or ids != members(data, 'train'):
        raise ValueError('unexpected installed AppWorld train split')
    held = set().union(*(members(data, name) for name in ('dev', 'test_normal', 'test_challenge')))
    if {i.rsplit('_', 1)[0] for i in ids} & {i.rsplit('_', 1)[0] for i in held}:
        raise ValueError('AppWorld scenario overlap with dev or test')
    parent = Path(history) if history is not None else Path.cwd().parent
    previous = set()
    for job in parent.glob('delta2-evo-pilot-*/study/attempts/*/*/job.json'):
        row = json.loads(job.read_bytes())
        if row['benchmark'] == 'appworld':
            previous.add(row['task'])
    selected = tasks(previous)
    for item in selected['train'] + selected['validation']:
        root = data / 'tasks' / item['task']
        # Verify the grader is installed by path only. Its files stay host-only.
        if not (root / 'ground_truth/evaluation.py').is_file() or not (root / 'dbs').is_dir():
            raise ValueError('missing checker or database for ' + item['id'])
        spec = json.loads((root / 'specs.json').read_bytes())
        if not (spec.get('instruction') and spec.get('datetime') and
                (spec.get('supervisor') or spec.get('main_user'))):
            raise ValueError('missing public task fields for ' + item['id'])
    return selected


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', type=Path, default=Path('assets/assets/data'))
    parser.add_argument('--output', type=Path, default=Path('app_ready.json'))
    args = parser.parse_args()
    result = plan(args.data)
    if args.output.exists():
        if json.loads(args.output.read_bytes()) != result:
            raise ValueError('Refusing to overwrite a different AppWorld plan')
    else:
        with args.output.open('x', encoding='utf-8') as out:
            json.dump(result, out, indent=2)
    print('APP_READY', len(result['train']), len(result['validation']), digest(result))
