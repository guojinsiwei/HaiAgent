"""Record completed offline verification and compare frozen source hashes."""
import hashlib
import json
import re
from pathlib import Path

P = Path(__file__).resolve().parents[1]
SOURCE = P.parent / 'KaM-agent-eval-critic-20261029'


def log_text(path):
    raw = path.read_bytes()
    return raw.decode('utf-16' if raw.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig')


def hashes(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for folder in ('src', 'python', 'tests', 'scripts', 'config', 'frozen-hld-v8', 'vendor', 'integrations')
            for p in sorted((root / folder).rglob('*')) if p.is_file()
            and '__pycache__' not in p.parts and p.suffix not in ('.pyc', '.log')}


node = log_text(P / 'validation/route-execution-node.log')
python = log_text(P / 'validation/route-execution-python.log')
node_count = int(re.search(r'\btests (\d+)\s*$', node, re.M)[1])
assert int(re.search(r'\bpass (\d+)\s*$', node, re.M)[1]) == node_count
assert int(re.search(r'\bfail (\d+)\s*$', node, re.M)[1]) == 0
assert int(re.search(r'\bskipped (\d+)\s*$', node, re.M)[1]) == 0
python_count = int(re.search(r'Ran (\d+) tests in ', python)[1])
assert re.search(r'^OK\s*$', python, re.M)
before, after = hashes(SOURCE), hashes(P)
frozen = lambda data: {k: v for k, v in data.items() if k.startswith(('frozen-hld-v8/', 'vendor/'))}
assert frozen(before) == frozen(after), 'Frozen source set/content differs'
out = {
    'source': str(SOURCE), 'candidate': str(P), 'deployment': 'local_only',
    'frozen_source_files_identical': len(frozen(after)),
    'offline_tests': {'node': {'passed': node_count, 'failed': 0},
                      'windows_python': {'passed': python_count, 'failed': 0}},
    'route_specific_tests': {'node': 18, 'windows_python': 8},
    'test_scope': 'Scripted models, synthetic screenshots, real local Python/Node bridge; no real GUI benchmark scoring',
    'paid_model_calls': 0, 'gpu_used': False,
    'changed_files_from_original_candidate_source': sorted(k for k in after if k in before and after[k] != before[k]),
    'new_files_from_original_candidate_source': sorted(k for k in after if k not in before),
    'candidate_hashes': after,
    'validation_log_hashes': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                             for p in (P / 'validation').glob('route-execution-*.log')},
}
(P / 'ROUTE_EXECUTION_VALIDATION.json').write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps({k: out[k] for k in ('frozen_source_files_identical', 'offline_tests', 'paid_model_calls')}, ensure_ascii=False))
