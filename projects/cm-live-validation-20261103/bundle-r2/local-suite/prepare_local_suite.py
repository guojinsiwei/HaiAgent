"""Copy reviewed real frozen inputs without changing their contents. No model/GUI calls."""
from pathlib import Path
import hashlib
import json
import shutil

OUT = Path(__file__).resolve().parent
WORKSPACE = OUT.parents[2]
SOURCE = WORKSPACE / 'projects/yz-harness-evolution-v02-20261103/real-test-20261103/fixtures'
CASES = [
    ('webarena_verified-455-030ba8-23', 'normal', 'E11', 'pending'),
    ('webarena_verified-376-016fe3-14', 'failure', 'E5', 'ineffective'),
]

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    catalog = []
    for directory in sorted(SOURCE.iterdir()):
        freeze = json.loads((directory / 'freeze.json').read_bytes())
        state = json.loads((directory / 'controller.json').read_bytes())
        assert not state.get('halted'), directory.name
        for name, expected in freeze['files'].items():
            assert digest(directory / name) == expected, (directory.name, name)
        catalog.append({'name': directory.name, 'task_id': state['taskId'],
                        'role': freeze['role'], 'stage': freeze['stage'],
                        'original_kind': freeze['kind'], 'original_rejected': freeze['rejected'],
                        'capture_state': freeze['capture_state'], 'hashes_verified': True})
    local_cases, provenance = [], []
    for name, kind, evidence_id, outcome in CASES:
        source, target = SOURCE / name, OUT / 'fixtures' / name
        if not target.exists():
            shutil.copytree(source, target)
        source_files = {str(p.relative_to(source)).replace('\\', '/'): digest(p)
                        for p in source.rglob('*') if p.is_file()}
        target_files = {str(p.relative_to(target)).replace('\\', '/'): digest(p)
                        for p in target.rglob('*') if p.is_file()}
        assert source_files == target_files, name
        state = json.loads((source / 'controller.json').read_bytes())
        local_cases.append({'case_id': name, 'task_id': state['taskId'], 'kind': kind,
                            'role': 'monitor', 'fixture_dir': 'fixtures/' + name,
                            'expect': {'checks': [
                                {'path': 'answer.latest_action.evidence_id', 'equals': evidence_id},
                                {'path': 'answer.latest_action.outcome', 'equals': outcome},
                                {'path': 'answer.completion_candidate', 'equals': False},
                            ]}})
        provenance.append({'case_id': name, 'source_directory': str(source),
                           'copied_directory': str(target), 'files': target_files})
    documents = {
        'fixture-catalog.json': {'schema_version': 1, 'model_calls': 0, 'gui_actions': 0,
                                'entries': catalog},
        'local-cases.json': {'schema_version': 1, 'local_cases': local_cases},
        'input-provenance.json': {'schema_version': 1, 'copies': provenance},
    }
    for name, value in documents.items():
        (OUT / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'verified_real_inputs': len(catalog), 'copied_reviewed_cases': len(local_cases),
                      'model_calls': 0, 'gui_actions': 0}))

if __name__ == '__main__':
    main()
