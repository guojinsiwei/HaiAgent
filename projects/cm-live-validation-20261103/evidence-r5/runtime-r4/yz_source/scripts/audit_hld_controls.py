"""Audit the GUI control migration against its preceding local candidate."""
import hashlib
import json
import re
from pathlib import Path

P = Path(__file__).resolve().parents[1]


def read_log(path):
    data = path.read_bytes()
    return data.decode('utf-16' if data.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig')


def source_hashes(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for folder in ('src', 'python', 'tests', 'scripts', 'config', 'frozen-hld-v8', 'vendor', 'integrations')
            for p in sorted((root / folder).rglob('*')) if p.is_file()
            and '__pycache__' not in p.parts and p.suffix not in ('.pyc', '.log')}


node = read_log(P / 'validation/hld-controls-node.log')
python = read_log(P / 'validation/hld-controls-python.log')
node_count = int(re.search(r'\btests (\d+)\s*$', node, re.M)[1])
assert int(re.search(r'\bpass (\d+)\s*$', node, re.M)[1]) == node_count
for metric in ('fail', 'skipped', 'cancelled'):
    assert int(re.search(r'\b' + metric + r' (\d+)\s*$', node, re.M)[1]) == 0
python_count = int(re.search(r'Ran (\d+) tests in ', python)[1])
assert re.search(r'^OK\s*$', python, re.M)
before = json.loads((P / 'ROUTE_EXECUTION_VALIDATION.json').read_text(encoding='utf-8'))['candidate_hashes']
after = source_hashes(P)
frozen = lambda source: {k: v for k, v in source.items() if k.startswith(('frozen-hld-v8/', 'vendor/'))}
assert frozen(before) == frozen(after), 'Frozen source changed'
result = {
    'candidate': str(P), 'baseline': 'ROUTE_EXECUTION_VALIDATION.json candidate_hashes',
    'status': 'implemented_local_only', 'live_experiment_modified': False,
    'mechanisms': ['native_failure_guard_and_evidence_linked_retry', 'gui_memory_binding_and_correction',
                   'subgoal_dependencies_and_revalidation', 'control_rejection_recovery_clock',
                   'solver_archive_query', 'measured_exploration_and_followup_binding'],
    'feature_flag': 'hld_controls', 'staging_default': True, 'roles': 5,
    'offline_tests': {'node': {'passed': node_count, 'failed': 0},
                      'windows_python': {'passed': python_count, 'failed': 0}},
    'new_dedicated_tests': {'node': 24, 'windows_python': 10},
    'evidence_scope': 'Scripted models and synthetic screenshots with real Python/Node/native-parser paths; no GUI benchmark run',
    'paid_model_calls': 0, 'gpu_used': False,
    'frozen_source_files_identical': len(frozen(after)),
    'changed_files': sorted(k for k in after if k in before and before[k] != after[k]),
    'new_files': sorted(set(after) - set(before)),
    'candidate_hashes': after,
    'log_hashes': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                   for p in (P / 'validation').glob('hld-controls-*.log')},
}
(P / 'HLD_CONTROL_VALIDATION.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps({k: result[k] for k in ('offline_tests', 'frozen_source_files_identical', 'changed_files', 'new_files')}, ensure_ascii=False))
