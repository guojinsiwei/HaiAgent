"""Offline reproduction using frozen source and recorded observations; zero API calls."""
from pathlib import Path
import ast, importlib.util, json

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / 'SUZ-planner-evidence-20261028'
spec = importlib.util.spec_from_file_location('gui_normalize', SOURCE/'python/gui_normalize.py')
normalizer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(normalizer)
report = {'model_calls': 0, 'normalizer': [], 'verification_deadlock': []}
for code in ['computer.terminate(status="success", answer="365.42")',
             'computer.terminate(status="success")',
             "pyautogui.press('enter')\ncomputer.wait()"]:
    try:
        output = normalizer.normalize_code(code)
        report['normalizer'].append({'input': code, 'output': output})
    except ValueError as exc:
        report['normalizer'].append({'input': code, 'error': str(exc)})

# Execute only the actual observation replacement statement in the deployed worker.
tree = ast.parse((HERE/'evidence/deployed-web_worker.py').read_text(encoding='utf-8'))
node = next(n for n in ast.walk(tree) if isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id=='obs' for t in n.targets)
            and isinstance(n.value, ast.Dict) and len(n.value.keys)==1
            and ast.unparse(n.value)=="{'screenshot': env.get_screenshot()}"
            and n.lineno > 110)
class FakeEnv:
    def get_screenshot(self): return b'latest-public-task-frame'
scope={'env':FakeEnv(), 'obs':{'screenshot':b'stable-frame',
       'transient_keyframes':[{'id':'after-action-proof'}], 'observation_sync':{'stable':True}}}
exec(compile(ast.Module(body=[node],type_ignores=[]),'deployed-worker-statement','exec'),scope)
report['deployed_observation_overwrite']={'line':node.lineno,'remaining_keys':list(scope['obs']),
    'lost_transients':'transient_keyframes' not in scope['obs'],
    'lost_synchronization_metadata':'observation_sync' not in scope['obs']}
for task in ['635','638']:
    bundle=json.loads((HERE/f'data/{task}-km.json').read_text(encoding='utf-8'))
    state=bundle['controller']; start=state['verification']['step']; current=f'F{start}'
    # Reproduce the deployed controller's existing-evidence filter at first verification.
    eligible=[e['id'] for e in state['evidence'].values()
              if e['frame_ids'][-1]==current and e['executed'] and e['complete']
              and e['action'].get('inspection') is True]
    forced=[t for t in state['transitions'] if t['action'].get('description')==
            'Await useful GUI proposal; no repeated Critic on unchanged evidence']
    report['verification_deadlock'].append({'task':task,'first_verification_step':start,
        'current_frame':current,'eligible_inspections':eligible,
        'final_check_evidence':[c['evidence_ids'] for c in state['verification']['checks']],
        'forced_WAIT_count':len(forced),'verdict_calls':sum(e.get('role')=='critic' and
        e.get('stage')=='verdict' for e in bundle['agent_events'])})
(HERE/'offline-probe-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False,indent=2))
