"""Reuse only explicitly reconciled evidence; changed inherited versions rerun."""
import copy
import hashlib
import json
from pathlib import Path


def reusable_result(manifest, case, task, config, version):
    if manifest is None:
        return None
    item = manifest['retained'].get(task['task_id'])
    if item is None:
        return None
    case = Path(case)
    if str(case.resolve()) != item['case']:
        raise ValueError('replay evidence directory differs from reconciliation')
    for relative, expected in item['sha256'].items():
        path = (case / relative).resolve()
        if not path.is_relative_to(case.resolve()):
            raise ValueError('replay evidence escapes case directory')
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError('reconciled evidence changed: '+relative)
    execution = json.loads((case/'execution.json').read_text())
    if execution['task'] != task or execution['config'] != config:
        raise ValueError('reconciled task/configuration changed')
    result = json.loads((case/item['result_file']).read_text())
    if result['status'] == 'model_protocol_failure':
        raise ValueError('invalidated protocol failure cannot be reused')
    if execution['version'] != version and result['status'] != 'engineering_failure':
        archive = Path(manifest['archive'])/'changed-inherited-version'/case.name
        archive.parent.mkdir(parents=True, exist_ok=True)
        root = Path(manifest['root']).resolve()
        if not case.resolve().is_relative_to(root) or not archive.resolve().is_relative_to(root):
            raise ValueError('replay archive must stay inside experiment root')
        if archive.exists():
            raise ValueError('changed-version attempt already archived')
        case.rename(archive)
        return None
    result = copy.deepcopy(result)
    result['runtime_source'] = execution['source_sha256']
    return result
