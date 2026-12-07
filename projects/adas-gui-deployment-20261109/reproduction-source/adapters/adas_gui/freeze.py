"""Content-addressed frozen policy bundles; loading never invokes an optimizer."""
import hashlib
import json
from pathlib import Path

from common.evaluator import write_json

PROJECT = Path(__file__).resolve().parents[2]


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def freeze_candidate(candidate_dir, output_dir, config, manifests=None):
    candidate_dir, output_dir = Path(candidate_dir), Path(output_dir)
    candidate = json.loads((candidate_dir / 'candidate.json').read_text(encoding='utf-8'))
    code = (candidate_dir / 'code.py').read_text(encoding='utf-8')
    if candidate.get('status') != 'evaluated':
        raise ValueError('Only an evaluated candidate can be frozen')
    if hashlib.sha256(code.encode()).hexdigest() != candidate['code_sha256']:
        raise ValueError('Candidate source hash mismatch')
    project = PROJECT
    required_inputs = ('upstream-lock.json', 'requirements.lock', 'adapters/adas_gui/prompts.py', 'configs/action_protocol.json')
    runtime_files = [*sorted((project / 'common').glob('*.py')),
                     *(project / 'adapters' / 'adas_gui' / name for name in ('offline.py', 'cli.py', 'freeze.py'))]
    for source in (*required_inputs, *(file.relative_to(project) for file in runtime_files)):
        if not (project / source).is_file():
            raise ValueError(f'Missing freeze input: {source}')
    if output_dir.exists() and any(output_dir.iterdir()):
        raise ValueError('Frozen output must be empty; refusing overwrite')
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / 'code.py').write_text(code, encoding='utf-8', newline='\n')
    write_json(output_dir / 'candidate.json', candidate)
    write_json(output_dir / 'config.json', config)
    write_json(output_dir / 'manifests.json', manifests or {})
    for source in required_inputs:
        path = project / source
        target = output_dir / Path(source).name
        target.write_bytes(path.read_bytes())
    runtime = {str(file.relative_to(project)).replace('\\', '/'): sha256(file) for file in runtime_files}
    write_json(output_dir / 'runtime-manifest.json', runtime)
    hashes = {path.name: sha256(path) for path in sorted(output_dir.iterdir()) if path.is_file()}
    write_json(output_dir / 'frozen.json', {'format_version': 1, 'candidate_id': candidate['candidate_id'],
               'hashes': hashes, 'synthetic': config.get('mode') == 'offline'})
    return output_dir.resolve()


def load_frozen(path):
    path = Path(path)
    manifest = json.loads((path / 'frozen.json').read_text(encoding='utf-8'))
    for name, expected in manifest['hashes'].items():
        if Path(name).name != name or not (path / name).is_file() or sha256(path / name) != expected:
            raise ValueError(f'Frozen hash mismatch: {name}')
    for required in ('code.py', 'candidate.json', 'config.json', 'manifests.json'):
        if required not in manifest['hashes']:
            raise ValueError(f'Missing required frozen hash: {required}')
    project = Path(__file__).resolve().parents[2]
    if 'runtime-manifest.json' in manifest['hashes']:
        runtime = json.loads((path / 'runtime-manifest.json').read_text(encoding='utf-8'))
        for name, expected in runtime.items():
            target = (project / name).resolve()
            if not target.is_relative_to(project) or not target.is_file() or sha256(target) != expected:
                raise ValueError(f'Runtime hash mismatch: {name}')
    return {'code': (path / 'code.py').read_text(encoding='utf-8'),
            'config': json.loads((path / 'config.json').read_text(encoding='utf-8')),
            'manifests': json.loads((path / 'manifests.json').read_text(encoding='utf-8')), 'metadata': manifest}
