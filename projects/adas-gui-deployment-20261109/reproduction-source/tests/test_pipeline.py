import json
import subprocess
import sys
from pathlib import Path

import pytest


def test_evaluator_resets_task_state_and_hides_score(tmp_path):
    from common.budget import Budget
    from common.evaluator import EpisodeEvaluator
    from common.model_client import ModelClient
    from adapters.adas_gui.offline import FixtureTransport
    budget = Budget({'episodes': 10, 'model_requests': 100, 'tokens': 1000000})
    model = ModelClient(config={}, transport=FixtureTransport(), ledger=tmp_path / 'usage.jsonl', budget=budget)
    tasks = [{'task_id': 'a', 'instruction': 'Type hello, then finish.', 'goal': {'text': 'hello'}},
             {'task_id': 'b', 'instruction': 'Type world, then finish.', 'goal': {'text': 'world'}}]
    evaluator = EpisodeEvaluator(model, budget, {'opt': tasks}, tmp_path, {'repeats': 2})
    code = "def run(task, ctx):\n    ctx.act({'type':'type','text':task['instruction'].split()[1].strip(',')})\n    ctx.finish()\n"
    rows = evaluator(code, 'candidate')
    assert len(rows) == 4
    assert [r['score'] for r in rows] == [1.0] * 4
    assert len({r['episode_id'] for r in rows}) == 4
    denied = evaluator("def run(task, ctx):\n    ctx.score()\n", 'denied')
    assert all(r['status'] == 'program_error' and r['score'] == 0 for r in denied)


def test_evaluator_enforces_actions_before_side_effect(tmp_path):
    from common.budget import Budget
    from common.evaluator import EpisodeEvaluator
    from common.model_client import ModelClient
    from adapters.adas_gui.offline import FixtureTransport
    budget = Budget({'episodes': 2, 'model_requests': 20, 'tokens': 100000})
    model = ModelClient(config={}, transport=FixtureTransport(), ledger=[], budget=budget)
    task = {'task_id': 'a', 'instruction': 'Type hello, then finish.', 'goal': {'text': 'hello'}}
    evaluator = EpisodeEvaluator(model, budget, {'opt': [task]}, tmp_path, {'max_actions': 1})
    rows = evaluator("def run(task, ctx):\n    ctx.act({'type':'type','text':'hello'})\n    ctx.act({'type':'type','text':'bad'})\n    ctx.finish()\n", 'c')
    assert rows[0]['status'] == 'budget_stop'
    trace = json.loads(Path(rows[0]['trace_path']).read_text(encoding='utf-8'))
    assert sum(e['method'] == 'act' and e['status'] == 'ok' for e in trace) == 1


def test_freeze_detects_code_and_configuration_tampering(tmp_path):
    from adapters.adas_gui.freeze import freeze_candidate, load_frozen
    candidate = tmp_path / 'candidate'
    candidate.mkdir()
    code = 'def run(task, ctx):\n    ctx.finish()\n'
    (candidate / 'code.py').write_text(code, encoding='utf-8')
    import hashlib
    (candidate / 'candidate.json').write_text(json.dumps({'candidate_id': 'seed_000', 'status': 'evaluated',
        'code_sha256': hashlib.sha256(code.encode()).hexdigest()}), encoding='utf-8')
    frozen = freeze_candidate(candidate, tmp_path / 'frozen', {'mode': 'offline'})
    assert load_frozen(frozen)['code'] == code
    hashes = json.loads((frozen / 'runtime-manifest.json').read_text(encoding='utf-8'))
    assert 'adapters/adas_gui/offline.py' in hashes
    (frozen / 'config.json').write_text('{"mode":"live"}', encoding='utf-8')
    with pytest.raises(ValueError, match='hash'):
        load_frozen(frozen)


def test_freeze_refuses_missing_provenance_before_writing(tmp_path, monkeypatch):
    import hashlib
    import adapters.adas_gui.freeze as module
    candidate = tmp_path / 'candidate'
    candidate.mkdir()
    code = 'def run(task, ctx):\n    ctx.finish()\n'
    (candidate / 'code.py').write_text(code, encoding='utf-8')
    (candidate / 'candidate.json').write_text(json.dumps({'candidate_id': 'c', 'status': 'evaluated',
        'code_sha256': hashlib.sha256(code.encode()).hexdigest()}), encoding='utf-8')
    project = tmp_path / 'missing-provenance'
    project.mkdir()
    monkeypatch.setattr(module, 'PROJECT', project, raising=False)
    with pytest.raises(ValueError, match='Missing freeze input'):
        module.freeze_candidate(candidate, tmp_path / 'frozen', {'mode': 'offline'})
    assert not (tmp_path / 'frozen').exists()


def test_local_image_path_is_not_treated_as_multimodal_input():
    from common.budget import Budget
    from common.model_client import ModelClient
    records = []
    budget = Budget({'model_requests': 1, 'tokens': 10000, 'cost_usd': 0})
    model = ModelClient({}, lambda request: {}, records, budget)
    with pytest.raises(ValueError, match='data URL'):
        model.complete('actor', [], images=['C:/private/screenshot.png'])
    assert budget.snapshot()['used']['model_requests'] == 0


def test_live_config_is_rejected_without_starting_anything():
    from adapters.adas_gui.cli import validate_config
    with pytest.raises(ValueError, match='live'):
        validate_config({'mode': 'live'})


@pytest.mark.parametrize('section,key,value', [('budget', 'tokens', float('nan')),
    ('episode', 'repeats', 1.5), ('episode', 'max_seconds', float('inf')),
    ('search', 'new_candidates', True)])
def test_config_check_rejects_nonfinite_and_fractional_limits(section, key, value):
    from adapters.adas_gui.cli import validate_config
    project = Path(__file__).resolve().parents[1]
    config = json.loads((project / 'configs' / 'offline.json').read_text(encoding='utf-8'))
    config[section][key] = value
    with pytest.raises(ValueError):
        validate_config(config)


def test_model_ledger_has_replayable_public_request_and_response():
    from common.budget import Budget
    from common.model_client import ModelClient
    records = []
    model = ModelClient({'model_id': 'synthetic-fixture-v1'},
        lambda request: {'content': {'action': {'type': 'finish'}},
                         'usage': {'input_tokens': 1, 'output_tokens': 2}},
        records, Budget({'model_requests': 1, 'tokens': 10000, 'cost_usd': 0}))
    model.complete('GUI Navigator', [{'role': 'user', 'content': 'Inspect image'}],
                   images=['data:image/png;base64,AAAA'])
    assert records[0]['request']['model'] == 'synthetic-fixture-v1'
    assert records[0]['request']['images'] == ['data:image/png;base64,AAAA']
    assert records[-1]['response'] == {'action': {'type': 'finish'}}


def test_selection_uses_independent_scores_and_token_tie_break(tmp_path):
    from common.evaluator import select_candidate
    archive = [{'candidate_id': 'a', 'code': 'a', 'fitness': {'mean_score': 1, 'tokens': 50}},
               {'candidate_id': 'b', 'code': 'b', 'fitness': {'mean_score': .8, 'tokens': 5}},
               {'candidate_id': 'c', 'code': 'c', 'fitness': {'mean_score': .7, 'tokens': 7}}]
    def evaluate(code, candidate_id, split='opt'):
        assert split == 'select'
        return [{'score': .5, 'tokens': {'a': 30, 'b': 20, 'c': 20}[code]}]
    selected = select_candidate(archive, evaluate, tmp_path / 'selection.json')
    assert selected['candidate_id'] == 'b'


def test_cli_offline_pipeline_and_frozen_replay(tmp_path):
    project = Path(__file__).resolve().parents[1]
    config = json.loads((project / 'configs' / 'offline.json').read_text(encoding='utf-8'))
    config['output_dir'] = str(tmp_path / 'run')
    for split in ('opt', 'select'):
        manifest = tmp_path / (split + '.json')
        manifest.write_bytes((project / config['manifests'][split]).read_bytes())
        config['manifests'][split] = str(manifest)
    path = tmp_path / 'config.json'
    path.write_text(json.dumps(config), encoding='utf-8')
    def cli(*args):
        result = subprocess.run([sys.executable, '-m', 'adapters.adas_gui.cli', *args], cwd=project,
                                capture_output=True, text=True, timeout=90)
        assert result.returncode == 0, result.stdout + result.stderr
        return json.loads(result.stdout)
    checked = cli('check', '--config', str(path))
    assert checked['mode'] == 'offline'
    run = cli('optimize', '--config', str(path), '--dry-run')
    assert run['archive_size'] == 8
    usage_path = Path(config['output_dir']) / 'usage.jsonl'
    original_usage = usage_path.read_bytes()
    resumed = cli('optimize', '--config', str(path), '--dry-run')
    assert resumed['selected'] == run['selected']
    assert usage_path.read_bytes() == original_usage
    frozen = cli('freeze', '--candidate', str(Path(config['output_dir']) / 'candidates' / run['selected']),
                 '--config', str(path), '--output', str(tmp_path / 'frozen'))
    result = cli('evaluate', '--frozen', frozen['frozen_dir'], '--manifest', str(project / 'configs' / 'test.json'),
                 '--output', str(tmp_path / 'test'))
    assert result['synthetic'] is True
    assert result['episodes'] == 1
    assert result['mean_score'] == 1.0
    Path(config['manifests']['opt']).write_text('[{"task_id":"changed","instruction":"Type changed, then finish.","goal":{"text":"changed"}}]', encoding='utf-8')
    changed = subprocess.run([sys.executable, '-m', 'adapters.adas_gui.cli', 'optimize', '--config', str(path), '--dry-run'],
                             cwd=project, capture_output=True, text=True, timeout=90)
    assert changed.returncode == 2
    assert 'manifest' in changed.stderr.lower()
    assert usage_path.read_bytes() == original_usage
