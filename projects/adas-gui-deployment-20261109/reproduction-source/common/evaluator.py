"""Trusted episode lifecycle. No evaluator handle is ever sent to a candidate."""
from __future__ import annotations

import hashlib
import json
import time
import uuid
from pathlib import Path

from common.budget import Budget, BudgetExceeded
from common.gui_broker import SimulatedGUI
from common.isolation import run_candidate


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(path)


class EpisodeEvaluator:
    """Offline evaluator; an explicit factory seam is reserved for vetted live backends."""

    def __init__(self, model, budget, manifests, output_dir, config=None):
        self.model, self.budget = model, budget
        self.manifests = manifests
        self.output_dir = Path(output_dir)
        self.config = config or {}

    def __call__(self, code, candidate_id, split='opt'):
        if split not in self.manifests:
            raise ValueError(f'Missing {split} manifest')
        repeats = self.config.get('repeats', 1) if split != 'test' else self.config.get('test_repeats', 1)
        results = []
        for task in self.manifests[split]:
            for repeat in range(repeats):
                self.budget.consume('episodes')
                results.append(self._episode(code, candidate_id, task, repeat, split))
        return results

    def _episode(self, code, candidate_id, task, repeat, split):
        episode_id = uuid.uuid4().hex
        folder = self.output_dir / 'episodes' / episode_id
        folder.mkdir(parents=True)
        started = time.monotonic()
        gui = SimulatedGUI(task)
        # Only this dict crosses the process boundary: no task id, goals or fixture state.
        public_task = {'instruction': task['instruction']}
        local = Budget({'actions': self.config.get('max_actions', 50),
                        'observations': self.config.get('max_observations', 200),
                        'model_requests': self.config.get('max_model_requests', 150)})
        trace, finished = [], False
        last_observation = 0.0
        usage_start = len(self.model.records)
        # Persist an uncompleted marker before starting the worker. Never replay it automatically.
        write_json(folder / 'pending.json', {'episode_id': episode_id, 'candidate_id': candidate_id,
                   'task_id': task['task_id'], 'repeat': repeat, 'split': split})

        def handler(method, params):
            nonlocal finished, last_observation
            if finished:
                raise ValueError('Episode already finished')
            if time.monotonic() - started >= self.config.get('max_seconds', 30):
                raise BudgetExceeded('Episode seconds exhausted')
            event = {'method': method, 'params': params, 'time_seconds': time.monotonic() - started}
            try:
                if method == 'observe':
                    local.consume('observations')
                    now = time.monotonic()
                    minimum = self.config.get('min_observe_interval', 0.0)
                    if now - last_observation < minimum:
                        raise BudgetExceeded('Observation request frequency exceeded')
                    last_observation = now
                    response = gui.observe()
                elif method == 'act':
                    local.consume('actions')
                    local.consume('observations')
                    response = gui.act(params['action'])
                elif method == 'llm':
                    local.consume('model_requests')
                    response = self.model.complete(role=params['role'], messages=params['messages'],
                        images=params.get('images'), response_schema=params.get('response_schema'),
                        phase={'opt': 'optimization', 'select': 'selection', 'test': 'test'}[split])
                elif method == 'finish':
                    finished = True
                    response = gui.finish(params.get('answer'))
                else:
                    raise ValueError(f'Unsupported candidate capability: {method}')
                event['status'] = 'ok'
                event['result'] = response
                return response
            except Exception as exc:
                event.update(status='rejected', error=f'{type(exc).__name__}: {exc}')
                raise
            finally:
                trace.append(event)
                write_json(folder / 'trace.json', trace)

        outcome = run_candidate(code, public_task, handler, timeout=self.config.get('max_seconds', 30))
        status = outcome['status']
        # A return without ctx.finish is an incomplete episode, never successful submission.
        if status == 'finished' and not finished:
            status = 'program_error'
            outcome['error'] = 'Candidate returned without ctx.finish()'
        records = self.model.records[usage_start:]
        completed = [r for r in records if r.get('status') != 'pending']
        result = {'episode_id': episode_id, 'candidate_id': candidate_id, 'task_id': task['task_id'],
                  'repeat': repeat, 'split': split, 'status': status,
                  'score': gui.score() if status == 'finished' else 0.0,
                  'tokens': sum(r.get('tokens', 0) for r in completed),
                  'cost_usd': sum(r.get('cost_usd', 0) or 0 for r in completed),
                  'elapsed_seconds': time.monotonic() - started,
                  'code_sha256': hashlib.sha256(code.encode()).hexdigest(),
                  'budget': local.snapshot(), 'synthetic': True,
                  'trace_path': str((folder / 'trace.json').resolve())}
        if outcome.get('error'):
            result['error'] = outcome['error']
        if outcome.get('error_kind'):
            result['error_kind'] = outcome['error_kind']
        write_json(folder / 'result.json', result)
        write_json(folder / 'pending.json', {'completed': True, 'episode_id': episode_id})
        return result


def select_candidate(archive, evaluate, output_path, top_k=3):
    if not archive:
        raise ValueError('No evaluated candidates to select')
    shortlist = sorted(archive, key=lambda c: (-c['fitness']['mean_score'], c['fitness']['tokens'], c['candidate_id']))[:top_k]
    records = []
    for candidate in shortlist:
        rows = evaluate(candidate['code'], candidate['candidate_id'], split='select')
        if not rows:
            raise ValueError('Empty selection evaluation')
        records.append({'candidate_id': candidate['candidate_id'],
                        'mean_score': sum(row['score'] for row in rows) / len(rows),
                        'tokens': sum(row['tokens'] for row in rows), 'evaluations': rows})
    records.sort(key=lambda r: (-r['mean_score'], r['tokens'], r['candidate_id']))
    selected = records[0]
    write_json(output_path, {'selected': selected['candidate_id'], 'split': 'select', 'candidates': records, 'synthetic': True})
    return selected
