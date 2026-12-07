"""Resolve the active shared experience version exactly once for a new task."""
import copy
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]

def resolve_collaboration_config(config, run_dir, node='node'):
    result = copy.deepcopy(config)
    registry = result.get('collaboration_registry')
    pinned = result.get('collaboration_evolution')
    if registry is None and pinned is None:
        return result
    if registry is not None and pinned is not None:
        raise ValueError('choose active registry or pinned collaboration config')
    if any(result.get(k) for k in ('harness_evolution', 'context_evolution')):
        raise ValueError('collaboration has exclusive ownership of experience guidance')
    if not result.get('structured_context') or not result.get('adaptive_recovery'):
        raise ValueError('collaboration requires structured context and adaptive recovery')
    expected = result.get('collaboration_source_sha256')
    if not isinstance(expected, str) or len(expected) != 64:
        raise ValueError('collaboration runtime source hash required')
    command = [node, str(ROOT / 'cli.mjs')]
    if registry is not None:
        if not isinstance(registry, dict) or set(registry) != {'directory', 'mode'}:
            raise ValueError('invalid collaboration registry configuration')
        if registry['mode'] not in ('shadow', 'enforce') or not Path(registry['directory']).is_absolute():
            raise ValueError('absolute collaboration registry directory and valid mode required')
        command += ['runtime-config', '--registry', registry['directory'], '--mode', registry['mode']]
    else:
        command += ['lock']
    completed = subprocess.run(command, capture_output=True, text=True, encoding='utf-8', timeout=45, check=True)
    resolved = json.loads(completed.stdout)
    actual = resolved['runtime_sha256'] if registry is not None else resolved['sha256']
    if expected != actual:
        raise ValueError('collaboration runtime source changed; revalidate before use')
    if registry is not None:
        result['collaboration_evolution'] = resolved['config']
        del result['collaboration_registry']
    audit = {'schema_version': 1, 'runtime_sha256': actual,
             'registry_version_id': resolved.get('registry_version_id'),
             'collaboration_evolution': result['collaboration_evolution']}
    directory = Path(run_dir)
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / 'collaboration-config.json').open('x', encoding='utf-8') as stream:
        json.dump(audit, stream, ensure_ascii=False, indent=2)
    return result
