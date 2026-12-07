"""Local closed-loop wiring experiments with a synthetic desktop and scripted models.

The real agent, controller, memory, action parser, cost ledger and completion gates run.
Only the desktop and model are test doubles. Paired interventions measure message wiring
in this fixture; they do not estimate a real model's vision, intelligence or GUI success.
"""
from __future__ import annotations
import argparse
import ast
import base64
from collections import Counter
import copy
import io
import json
from pathlib import Path
from unittest.mock import patch
from PIL import Image, ImageDraw
from .runtime import MeteredClient
from .suz_agent import SUZAgent

TASK = 'Save the document as report.txt'
SCREENS = ('editor', 'menu', 'dialog', 'named_dialog', 'saved')
COLORS = {name: (240 - 10 * i, 246, 250) for i, name in enumerate(SCREENS)}


class DesktopFixture:
    def __init__(self):
        self.screen = 'editor'
        self.history = []

    def screenshot(self):
        image = Image.new('RGB', (560, 560), COLORS[self.screen])
        draw = ImageDraw.Draw(image)
        draw.text((15, 15), 'File', fill='black')
        draw.text((20, 75), 'report.txt - Saved' if self.screen == 'saved' else 'Untitled - Unsaved', fill='black')
        draw.text((20, 95), 'Use File menu for named copies', fill='black')
        draw.rectangle((215, 115, 345, 165), fill='#d4d7dd')
        draw.text((260, 135), 'Save', fill='#929292')
        if self.screen == 'menu':
            draw.rectangle((15, 45, 180, 115), fill='white', outline='black')
            draw.text((35, 65), 'Save As...', fill='black')
        if self.screen in ('dialog', 'named_dialog'):
            draw.rectangle((70, 200, 490, 420), fill='white', outline='black')
            draw.text((90, 220), 'Save document', fill='black')
            draw.rectangle((95, 280, 460, 320), outline='black')
            draw.text((105, 290), 'report.txt' if self.screen == 'named_dialog' else '', fill='black')
            draw.text((395, 365), 'Save', fill='black')
        output = io.BytesIO()
        image.save(output, format='PNG')
        return output.getvalue()

    def step(self, actions):
        before = self.screen
        for action in actions:
            if action in ('DONE', 'FAIL', 'WAIT'):
                continue
            # Interpret a tiny literal action subset. Never exec a generated program.
            for item in ast.parse(action).body:
                if not isinstance(item, ast.Expr) or not isinstance(item.value, ast.Call):
                    continue
                call = item.value
                if not isinstance(call.func, ast.Attribute):
                    continue
                args = [ast.literal_eval(a) for a in call.args]
                kwargs = {a.arg: ast.literal_eval(a.value) for a in call.keywords}
                if call.func.attr == 'write' and self.screen == 'dialog' and args[0] == 'report.txt':
                    self.screen = 'named_dialog'
                if call.func.attr == 'click':
                    x, y = (args[:2] if len(args) >= 2 else (kwargs.get('x'), kwargs.get('y')))
                    if x is None or y is None:
                        continue
                    if self.screen == 'editor' and x < 70 and y < 45:
                        self.screen = 'menu'
                    elif self.screen == 'menu' and 20 <= x <= 180 and 45 <= y <= 110:
                        self.screen = 'dialog'
                    elif self.screen == 'named_dialog' and 350 <= x <= 480 and 340 <= y <= 410:
                        self.screen = 'saved'
        self.history.append({'before': before, 'actions': actions, 'after': self.screen})


def screen_from_image(url):
    """Decode the fixture palette, not a visual inference claim or production helper."""
    image = Image.open(io.BytesIO(base64.b64decode(url.split(',', 1)[1]))).convert('RGB')
    color = image.getpixel((image.width - 1, image.height - 1))
    return min(COLORS, key=lambda name: sum(abs(a - b) for a, b in zip(COLORS[name], color)))


class FixtureModel:
    def __init__(self, *, semantic_hint=False, mask_semantics=False, ignore_route=False,
                 converter_failures=0, premature_done=False, false_saved=False, trust_false=False):
        self.semantic_hint = semantic_hint
        self.mask_semantics = mask_semantics
        self.ignore_route = ignore_route
        self.converter_failures = converter_failures
        self.premature_done = premature_done
        self.false_saved = false_saved
        self.trust_false = trust_false
        self.calls = []
        self.solver_calls = 0

    def __call__(self, payload):
        system = payload['messages'][0]['content']
        role = ('converter' if 'GUI semantic converter' in system else
                'planner' if 'semantic direction planner' in system else
                'monitor' if 'BEFORE and AFTER' in system else
                'critic' if 'stage=plan' in system or 'Independently compare the ORIGINAL' in system else 'solver')
        user = next(m for m in reversed(payload['messages'])
                    if m['role'] == 'user' and isinstance(m['content'], list))
        frames = {}
        label = None
        for block in user['content']:
            if block.get('type') == 'text' and block['text'].startswith('Screenshot F'):
                label = block['text'].split()[-1]
            elif block.get('type') == 'image_url' and label:
                frames[label] = screen_from_image(block['image_url']['url'])
                label = None
        context = json.loads(user['content'][0]['text']) if role != 'solver' else None
        if context is not None:
            context = copy.deepcopy(context)
            if self.mask_semantics:
                context.pop('semantic_trace', None)
            screen = frames[context['frame_id']]
        else:
            screen = screen_from_image(next(c['image_url']['url'] for c in user['content'] if c.get('type') == 'image_url'))
            guidance = next((c['text'] for c in user['content'] if c.get('type') == 'text' and
                             c['text'].startswith('SUZ controller guidance')), None)
            context = json.loads(guidance[guidance.index('\n{') + 1:]) if guidance else {}
            if self.mask_semantics:
                context.pop('semantic_trace', None)
        self.calls.append({'role': role, 'frame': context.get('frame_id'), 'screen': screen,
                           'semantic_status': context.get('semantic_trace', {}).get('status')})
        ids = list(context.get('evidence', {}))
        if role == 'converter':
            if self.converter_failures:
                self.converter_failures -= 1
                return self.response('{}')
            value = {'current_state': {'frame_id': context['frame_id'], 'app': 'Fixture Editor', 'surface': screen,
                'visible_facts': ['report.txt - Saved'] if self.false_saved else
                    [screen, 'Use File menu for named copies'], 'unknowns': ['Real filesystem persistence is outside this fixture']},
                'transitions': [{'evidence_id': eid, 'before_frame_id': row['frame_ids'][0],
                    'after_frame_id': row['frame_ids'][1], 'operation': row['action']['description'],
                    'observed_changes': [frames[row['frame_ids'][0]] + ' -> ' + frames[row['frame_ids'][1]]]
                        if frames[row['frame_ids'][0]] != frames[row['frame_ids'][1]] else [],
                    'unchanged': [frames[row['frame_ids'][1]]] if frames[row['frame_ids'][0]] == frames[row['frame_ids'][1]] else [],
                    'unknowns': ['Persistence outside fixture unknown']} for eid, row in context['evidence'].items()],
                'segments': [{'summary': 'Observed fixture interface transitions', 'evidence_ids': ids}] if ids else []}
        elif role == 'monitor':
            active = context['planner']['active_route']['id']
            current_ids = [eid for eid in ids if context['evidence'][eid]['semanticRoute'] == active]
            # Memory recall can append older transitions after the current one.
            # Identify the current transition by its observed frame, never map order.
            latest = next(eid for eid in ids if context['evidence'][eid]['frame_ids'][-1] == context['frame_id'])
            prior = sorted((eid for eid in current_ids if eid != latest),
                           key=lambda eid: int(context['evidence'][eid]['frame_ids'][-1][1:]))
            stalled = latest in current_ids and bool(prior) and screen == 'editor'
            evidence_ids = prior[-1:] + [latest] if stalled else [latest]
            value = {'verdict': 'stalled' if stalled else 'progress' if screen != 'editor' else 'uncertain',
                     'reason': 'Observed fixture transitions', 'evidence_ids': evidence_ids, 'memories': []}
            if stalled:
                value['memories'] = [{'kind': 'blocker', 'conclusion': 'Toolbar Save remains inactive; File menu is available',
                    'condition': 'Fixture Editor editor surface', 'operation': 'Save document', 'evidence_ids': evidence_ids}]
        elif role == 'planner':
            abnormal = context['diagnosis_required']
            semantic = context.get('semantic_trace', {}).get('current') or {}
            has_hint = any('Use File menu' in f for f in semantic.get('visible_facts', []))
            mechanism = 'File menu Save As' if abnormal or self.semantic_hint and has_hint else 'Toolbar Save'
            value = {'task_model': {'problem': TASK, 'environment': 'Fixture Editor', 'unknowns': []},
                'new_routes': [{'id': 'N1', 'hypothesis': mechanism, 'mechanism': mechanism, 'target': 'document',
                    'steps': ['open save workflow', 'name and save document', 'inspect title'],
                    'progress_signal': 'report.txt Saved title', 'abandon_when': 'no interface transition', 'evidence_ids': ids[-2:]}],
                'evaluations': [{'route_id': r['id'], 'suitability': .1, 'disposition': 'retain',
                    'reason': 'Prior workflow stalled', 'evidence_ids': ids[-2:]} for r in context['retained_routes']] +
                    [{'route_id': 'N1', 'suitability': .9, 'disposition': 'retain', 'reason': 'Visible workflow', 'evidence_ids': ids[-2:]}],
                'reason': 'Use shared interface description and observed difficulties', 'evidence_ids': ids[-2:],
                'contrast': {'dimension': 'mechanism', 'reason': 'Toolbar to menu workflow'}}
            if abnormal:
                value['diagnosis'] = {'alternatives': [{'hypothesis': 'Toolbar Save unavailable',
                    'check': 'Open File menu', 'difference': 'Use menu workflow', 'evidence_ids': ids[-2:]}]}
            if context['memory']:
                value['memory_review'] = {'ids': [m['id'] for m in context['memory']], 'decision': 'different_route',
                    'observed_result': 'Toolbar did not advance', 'applicability': 'Same editor surface',
                    'reason': 'Use menu after ineffective toolbar attempts'}
        elif role == 'critic':
            met = screen == 'saved'
            if context['stage'] == 'plan':
                value = {'obligations': [{'id': 'G1', 'quote': 'report.txt', 'predicate': 'Visible saved report.txt title'}]}
            elif context['stage'] == 'audit':
                value = {'decision': 'supported' if met else 'inspect', 'target': 'Fixture Editor document',
                    'requested_effect': 'Save report.txt', 'observed_effect': 'Saved title' if met else 'Unsaved interface',
                    'equivalent': met, 'unverified': [] if met else ['Saved result'], 'frame_ids': [context['frame_id']],
                    'reason': 'Independent raw fixture image', 'next_step': 'Complete save workflow'}
            else:
                value = {'decision': 'accept' if met else 'revise', 'assessments': [{'id': o['id'],
                    'status': 'met' if met else 'unknown', 'frame_ids': [context['frame_id']],
                    'basis': 'visible_result' if met else 'insufficient', 'reason': 'Raw fixture title',
                    'next_step': 'Complete save workflow'} for o in context['obligations']]}
        else:
            self.solver_calls += 1
            semantic = context.get('semantic_trace', {}).get('current') or {}
            false_claim = self.trust_false and 'report.txt - Saved' in semantic.get('visible_facts', [])
            mechanism = (context.get('planner', {}).get('active_route') or {}).get('mechanism', 'Toolbar Save')
            if screen == 'saved' or false_claim or self.premature_done and self.solver_calls == 1:
                action = 'computer.terminate(status="success")'
            elif self.ignore_route or 'File menu' not in mechanism:
                action = 'pyautogui.click(x=280, y=140)'
            else:
                action = {'editor': 'pyautogui.click(x=28, y=28)', 'menu': 'pyautogui.click(x=60, y=70)',
                    'dialog': 'pyautogui.write("report.txt")', 'named_dialog': 'pyautogui.click(x=420, y=370)'}[screen]
            value = '## Observation\nSynthetic interface\n## Thought\nFollow supplied route\n## Action\nSave document\n```python\n' + action + '\n```'
        return self.response(value)

    @staticmethod
    def response(value):
        return {'choices': [{'finish_reason': 'stop', 'message': {'content': value if isinstance(value, str) else json.dumps(value)}}],
                'usage': {'prompt_tokens': 100, 'completion_tokens': 50}}


CASES = [
    ('normal_semantic_guidance', {'semantic_hint': True}, {}, True),
    ('same_task_semantic_text_masked', {'semantic_hint': True, 'mask_semantics': True}, {}, True),
    ('stagnation_then_replan', {}, {}, True),
    ('same_task_route_guidance_ignored', {'ignore_route': True}, {}, False),
    ('converter_json_repaired', {'semantic_hint': True, 'converter_failures': 1}, {}, True),
    ('converter_unavailable_then_recovers', {'converter_failures': 2}, {}, True),
    ('premature_done_rejected_then_saved', {'semantic_hint': True, 'premature_done': True}, {}, True),
    ('false_semantic_success_rejected', {'false_saved': True, 'trust_false': True}, {}, False),
    ('request_limit_before_execution', {}, {'max_requests': 1}, False),
    ('baseline_only_solver', {}, {'mode': 'opencua_baseline'}, False),
]


def run_case(directory, name, model_options, config_options, expected_saved):
    directory.mkdir(parents=True)
    cfg = json.loads((Path(__file__).resolve().parents[1] / 'config/example.json').read_text())
    cfg.update(task_id=name, budget_cny=8, input_cny_per_million=2, output_cny_per_million=4,
               monitor_every=1, route_window=99, max_steps=12, max_rejected_done=3,
               semantic_completion_audit=True, active_verification=False,route_feedback=False,hld_critic=False,adaptive_recovery=False, **config_options)
    desktop, model = DesktopFixture(), FixtureModel(**model_options)
    agent = SUZAgent(cfg, directory, client=MeteredClient(cfg, directory, sender=model))
    outcomes = []
    try:
        with patch('urllib.request.urlopen', side_effect=AssertionError('local scenarios cannot access network')):
            for step in range(cfg['max_steps'] + 1):
                _, actions, info = agent.predict(TASK, {'screenshot': desktop.screenshot()})
                outcomes.append({'step': step, 'actions': actions, 'status': info['suz_status']})
                desktop.step(actions)
                agent.record_feedback('unknown', 'Synthetic desktop returned a screenshot')
                if actions in (['DONE'], ['FAIL']):
                    break
        snapshot = agent.bridge.call('snapshot')
        saved = desktop.screen == 'saved'
        counts = dict(Counter(row['role'] for row in agent.client.calls.values()))
        checks = {'fixture_result_matches_expectation': saved == expected_saved,
            'no_advisor_calls': 'advisor' not in counts,
            'unsaved_result_never_accepted': saved or outcomes[-1]['actions'] != ['DONE']}
        if expected_saved:
            checks['saved_result_accepted'] = outcomes[-1]['actions'] == ['DONE']
        if name == 'stagnation_then_replan':
            checks['monitor_causes_route_switch'] = snapshot['planner']['switches'] >= 1
            checks['memory_bound_to_route'] = len(snapshot['memoryEffects']) >= 1
            checks['no_role_protocol_errors'] = not snapshot['roleErrors']
        if name == 'converter_json_repaired':
            checks['converter_repaired_once'] = len([x for x in model.calls if x['role'] == 'converter' and x['frame'] == 'F0']) == 2
        if name == 'converter_unavailable_then_recovers':
            checks['failure_recorded_and_later_converted'] = any(e['role'] == 'converter' for e in snapshot['roleErrors']) and snapshot['semanticTrace']['current'] is not None
        if name in ('premature_done_rejected_then_saved', 'false_semantic_success_rejected'):
            checks['critic_rejected_unsupported_done'] = any(e['type'] == 'completion_requested' and not e['allowed'] for e in snapshot['events'])
        if name == 'request_limit_before_execution':
            checks['no_solver_request_or_pending_action'] = counts == {'converter': 1} and snapshot['pendingAction'] is None
        if name == 'baseline_only_solver':
            checks['only_solver_invoked'] = set(counts) == {'solver'}
        result = {'scenario': name, 'checks': checks, 'passed': all(checks.values()), 'fixture_saved': saved,
            'prediction_count': len(outcomes), 'role_counts': counts, 'route_switches': snapshot['planner']['switches'],
            'memory_items': len(snapshot['memory']['items']), 'memory_route_bindings': len(snapshot['memoryEffects']),
            'semantic_records': len(snapshot['semanticTrace']['records']), 'role_errors': snapshot['roleErrors'],
            'final_status': outcomes[-1]['status'], 'outcomes': outcomes, 'fixture_transitions': desktop.history,
            'live_model_calls': 0, 'real_spend_cny': 0, 'official_score': None}
        (directory / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        return result
    finally:
        agent.close()


def run(directory):
    directory = Path(directory).resolve()
    if directory.exists():
        raise ValueError('Use a fresh scenario output directory')
    directory.mkdir(parents=True)
    results = [run_case(directory / name, name, model, cfg, expected) for name, model, cfg, expected in CASES]
    by_name = {r['scenario']: r for r in results}
    comparisons = {
        'semantic_text_changes_scripted_path': by_name['normal_semantic_guidance']['prediction_count'] <
            by_name['same_task_semantic_text_masked']['prediction_count'],
        'route_guidance_changes_scripted_outcome': by_name['stagnation_then_replan']['fixture_saved'] and
            not by_name['same_task_route_guidance_ignored']['fixture_saved'],
    }
    summary = {'scope': 'synthetic desktop + scripted model closed-loop wiring only', 'scenario_count': len(results),
        'passed': sum(r['passed'] for r in results), 'comparisons': comparisons,
        'all_passed': all(r['passed'] for r in results) and all(comparisons.values()),
        'live_model_calls': 0, 'real_spend_cny': 0, 'results': results}
    (directory / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True)
    summary = run(parser.parse_args().output)
    print(json.dumps({k: v for k, v in summary.items() if k != 'results'}, ensure_ascii=False, indent=2))
    raise SystemExit(0 if summary['all_passed'] else 1)
