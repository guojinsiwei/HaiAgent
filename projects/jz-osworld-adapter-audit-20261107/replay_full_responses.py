"""Replay complete formerly unclassified Solver responses through native parsing."""
import contextlib
import collections
import importlib
import io
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
JZ = HERE.parent / 'JZ'
sys.path.insert(0, str(JZ / 'yz_source'))
from python.gui_normalize import normalize_response, validate_actions
from python.compat import adapt_response
from python.upstream import load_official


def main():
    official = load_official()
    with tempfile.TemporaryDirectory(dir=HERE) as temporary:
        package = Path(temporary) / 'original_adapter'
        package.mkdir()
        (package / '__init__.py').write_text('')
        for name in ('gui_normalize', 'protocol_normalization'):
            (package / (name + '.py')).write_bytes((HERE / ('before_' + name + '.py')).read_bytes())
        (package / 'answer_artifact.py').write_bytes((JZ / 'yz_source/python/answer_artifact.py').read_bytes())
        sys.path.insert(0, temporary)
        original = importlib.import_module('original_adapter.gui_normalize')
        def check(text, old):
            try:
                normalizer = original.normalize_response if old else normalize_response
                gate = original.validate_actions if old else validate_actions
                with contextlib.redirect_stdout(io.StringIO()):
                    prepared = adapt_response(normalizer(text), (1920, 1080))
                    _, actions, _ = official.parse_response_to_cot_and_action(prepared, (1920, 1080), 'absolute')
                    gate(actions)
                return {'parsed': True, 'actions': actions}
            except Exception as error:
                return {'parsed': False, 'error': type(error).__name__ + ': ' + str(error)}
        rows = []
        for line in (HERE / 'cases.jsonl').read_text(encoding='utf-8').splitlines():
            case = json.loads(line)
            if case['kind'] != 'unparsed_solver':
                continue
            rows.append({'id': case['id'], 'source': case['source'],
                         'before': check(case['raw'], True), 'after': check(case['raw'], False)})
        summary = {'cases': len(rows),
                   'before_parsed': sum(r['before']['parsed'] for r in rows),
                   'after_parsed': sum(r['after']['parsed'] for r in rows),
                   'newly_parsed': sum(not r['before']['parsed'] and r['after']['parsed'] for r in rows),
                   'newly_rejected': sum(r['before']['parsed'] and not r['after']['parsed'] for r in rows),
                   'new_rejection_reasons': dict(collections.Counter(r['after']['error'] for r in rows
                       if r['before']['parsed'] and not r['after']['parsed'])),
                   'api_calls': 0, 'gui_actions': 0,
                   'scope': 'full response -> native normalizer -> pinned parser -> action gate; no execution or success assertion'}
        (HERE / 'full-response-results.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf-8')
        (HERE / 'full-response-summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
        print(json.dumps(summary))


if __name__ == '__main__':
    main()
