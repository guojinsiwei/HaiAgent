"""Build, verify and launch independent repaired v5/v6 campaigns once."""
import argparse
import importlib
import json
from pathlib import Path
import sys

from server_command import run

WORKSPACE = Path(__file__).resolve().parents[2]
OUT = WORKSPACE/'SAGE_v6/runs/retrain72-20261126'
SOURCE = OUT/'source-deployments.json'
REMOTE = '/data/share/lizh639/'
PYTHON = REMOTE+'sage-3.0.3-zhb186-20261120/.venv/bin/python'
NAMES = {arm: f'sage-{arm}-guarded72-20261126' for arm in ('v5', 'v6')}

PROPOSAL = '''Return exactly JSON {workflow:<complete spec>,hypothesis:<failure mechanism and expected process improvement>}.
Start from parent; change one coherent mechanism supported by the supplied training traces.
Keep five permanent roles converter/planner/solver/monitor/critic. Preserve original requirements,
runtime checkpoint IDs, GUI constraints, completion protocol and independent Critic verification.
Never memorize benchmark answers, filenames, coordinates or target URLs in reusable behavior.
strategies maps roles to typed preference objects using ONLY strategy_options fields and enum values;
no free-text strategies. Empty profiles are allowed. Routes have begin/advance/recover/finish lists of
nodes {role,when,yes,no}; conditions always/replan/no_progress/evidence_missing/blocked.
Indices are zero-based. All reachable branches must terminate; cycles are forbidden. Express bounded
retries as distinct nodes in a DAG. Solver is unconditional terminal for action routes; Critic is
unconditional terminal for finish. Terminal edges are null. Converter is unconditional first node of
begin, cannot repeat or occur elsewhere; Critic only in finish. Retain every role across the graph.
Max24 nodes/route. Memory recent_frames/evidence_frames are integers1..32; context maps every role
to a list from task/plan/recent/subgoals/failures/monitor. Explain activation, expected added calls,
the failure being addressed and limitations. Confirmation/test evidence is unavailable.'''


def build(arm, source):
    project = WORKSPACE/f'SAGE_{arm}'
    sys.path.insert(0, str(project/'src'))
    module = importlib.import_module('sage'+arm[1:])
    reference = ('sage-v4-v5-learning-step8-20261125' if arm == 'v5'
                 else 'sage-v6-protocol601-pathfix-step8-20261125')
    old = source[reference]
    plan_name = 'matched-plan.json' if arm == 'v5' else 'learning-plan.json'
    original = old[plan_name]
    plan = {k: original[k] for k in ('seed', 'environment_seed', 'original_manifest_sha256',
            'validation', 'test', 'training_replacements', 'replacement_authorization')}
    plan.update(identity=NAMES[arm], train=original['train'][:72], training_target=72,
                development=original['validation'][:18], confirmation=original['validation'][18:],
                learning_step=8, task_concurrency=6 if arm == 'v5' else 4, api_concurrency=15,
                round_admission_tokens=0, cumulative_budget_limits=None, minimum_common_training=8,
                initial={arm: module.default_workflow().to_dict()},
                imported_trajectory_policy='No imported trajectories, policies or reviews; fresh attempts only.',
                protocol='72 fresh learning tasks; 18 development; one final 18-task confirmation; 66 frozen test.',
                historical_exposure='Validation and test IDs were used in previous research runs. This is a controlled regression study, not an unseen benchmark claim.',
                budget='No cumulative cap per user authorization; per-episode caps and canonical billing remain.')
    plan['rounds'] = [dict(train=plan['train'][i:i+8], validation=plan['development']) for i in range(0,72,8)]
    included = set(plan['train']+plan['validation']+plan['test'])
    plan['tasks'] = [row for row in original['tasks'] if row['id'] in included]
    instruction = PROPOSAL+f'\nWorkflow version={2 if arm == "v5" else 3}.'
    if arm == 'v6':
        instruction += '''
Top-level fields are version/routes/strategies/memory/procedures/signals.
procedures maps EACH role to 1..12 nodes {op,when,yes,no,error}. converter supports reason/invoke;
planner reason/select_evidence/revise_goals/invoke; others reason/select_evidence/invoke.
invoke is unconditional with all edges null. Every live yes/no/error branch must terminate at invoke;
no cycles. Conditions: always/replan/no_progress/blocked/evidence_missing/has_diagnosis/has_evidence/goals_changed/review_phase.
Local operations consume project calls. select_evidence selects up to4 actual archived frame refs;
revise_goals only splits/merges nonroot leaves or revises acyclic dependencies; original obligations
are immutable and revisions invalidate completion. Critic criteria extraction remains fixed.
signals={idle_threshold:1..6,visual_threshold:1..6}. Preserve every operation's typed output interface.'''
    else:
        instruction += '\nTop-level fields are version/routes/strategies/memory. Planner cannot revise goal IDs.'
    plan['v5_proposal_instruction' if arm == 'v5' else 'proposal_instruction'] = instruction
    config = {k:v for k,v in old['deployment.json'].items() if k not in ('v4_graph','jobs')}
    config.update(method='SAGE_'+arm, task_concurrency=plan['task_concurrency'], cumulative_budget_limits=None,
                  coordinator='matched_learning.py' if arm == 'v5' else 'campaign.py',
                  selection=plan['protocol'], budget_authorization='User requested repaired v5/v6 retraining and testing; cumulative cap previously cancelled.')
    files = {}
    for folder, glob in [('src/sage'+arm[1:], '*.py'), ('tests', 'test_*.py')]:
        for path in (project/folder).glob(glob):
            files[folder+'/'+path.name] = path.read_text(encoding='utf-8')
    runner_name = 'regression.py' if arm == 'v5' else 'runner.py'
    coordinator = 'matched_learning.py' if arm == 'v5' else 'campaign.py'
    for remote_name, path in {
        runner_name: project/'experiments'/runner_name,
        coordinator: project/'experiments'/coordinator,
        'selection_gate.py': project/'experiments/selection_gate.py',
        'test_selection_gate.py': project/'experiments/test_selection_gate.py',
        'native_environment.py': project/'experiments/native_environment.py',
        'supervise.py': WORKSPACE/'SAGE_v6/experiments/supervise.py',
    }.items():
        files[remote_name] = path.read_text(encoding='utf-8')
    files['shared_gui.py'] = old['shared_gui_source']
    files[plan_name] = json.dumps(plan, ensure_ascii=False, indent=2)
    files['deployment.json'] = json.dumps(config, ensure_ascii=False, indent=2)
    files['default-workflow.json'] = json.dumps(plan['initial'][arm], indent=2)
    files['VERSION.txt'] = module.__version__+'\n'
    folder = OUT/arm
    folder.mkdir(parents=True, exist_ok=True)
    for name in (plan_name, 'deployment.json', 'default-workflow.json'):
        (folder/name).write_text(files[name], encoding='utf-8')
    return dict(root=REMOTE+NAMES[arm], arm=arm, version=module.__version__, files=files,
                reference=REMOTE+reference,
                base_pins={p:h for p,h in old['deployment-pins.json'].items()
                           if p.startswith(config['base']+'/')})


DEPLOY = '''import pathlib,json,sys,hashlib,subprocess,os
data=json.load(sys.stdin);receipts=[]
for item in data:
 r=pathlib.Path(item['root']);assert not r.exists(),'Existing deployment retained: '+str(r)
 ref=pathlib.Path(item['reference'])
 protected={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (ref/'src').rglob('*.py')}
 pins=item['base_pins']
 assert pins,'Shared infrastructure pins required'
 for p,h in pins.items():assert hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()==h,p
 r.mkdir()
 for name,value in item['files'].items():
  p=r/name;assert p.resolve().is_relative_to(r);p.parent.mkdir(parents=True,exist_ok=True);p.write_text(value,encoding='utf-8')
 for p in r.rglob('*'):
  if p.is_file():pins[str(p)]=hashlib.sha256(p.read_bytes()).hexdigest()
 (r/'deployment-pins.json').write_text(json.dumps(pins,indent=2))
 for name in ('jobs','logs','workers','request-holds','rounds'):(r/name).mkdir()
 py=PYTHON
 env=dict(os.environ,PYTHONPATH=str(r/'src')+':'+str(r))
 checks=[]
 coordinator=json.loads((r/'deployment.json').read_text())['coordinator']
 for argv in ([py,'-m','unittest','discover','-s',str(r/'tests'),'-v'],[py,'-m','unittest','test_selection_gate','-v'],[py,str(r/coordinator),'--check']):
  p=subprocess.run(argv,cwd=r,env=env,capture_output=True,text=True,timeout=120)
  checks.append(dict(argv=argv,returncode=p.returncode,stdout=p.stdout,stderr=p.stderr))
 for p,h in protected.items():assert hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()==h,p
 receipt=dict(root=str(r),arm=item['arm'],version=item['version'],checks=checks,
  verified=all(p['returncode']==0 for p in checks),old_sources_unchanged=True,
  train=72,development=18,confirmation=18,test=66,at=__import__('time').time())
 (r/'DEPLOYED.json').write_text(json.dumps(receipt,indent=2));receipts.append(receipt)
print(json.dumps(receipts))
'''.replace('py=PYTHON', 'py='+repr(PYTHON))

START = '''import json,pathlib,subprocess,sys,os,time,fcntl
roots=json.load(sys.stdin);receipts=[]
for name in roots:
 r=pathlib.Path(name)
 with (r/'launch.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  assert json.loads((r/'DEPLOYED.json').read_text())['verified']
  assert not (r/'STARTED.json').exists(),'Never restart implicitly'
  assert not (r/'USER-STOP').exists()
  pins=json.loads((r/'deployment-pins.json').read_text())
  for path,h in pins.items():assert __import__('hashlib').sha256(pathlib.Path(path).read_bytes()).hexdigest()==h,path
  with (r/'supervisor.log').open('xb') as stream:
   p=subprocess.Popen([PYTHON,'-Bu',str(r/'supervise.py')],cwd=r,stdout=stream,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,start_new_session=True)
  receipt=dict(root=str(r),pid=p.pid,start=pathlib.Path('/proc',str(p.pid),'stat').read_text().split()[21],at=time.time())
  (r/'STARTED.json').write_text(json.dumps(receipt,indent=2));receipts.append(receipt)
print(json.dumps(receipts))
'''.replace('PYTHON',repr(PYTHON))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['build', 'deploy', 'start'])
    args = parser.parse_args()
    if args.action == 'start':
        output = run(START,json.dumps([REMOTE+NAMES[a] for a in ('v5','v6')]),timeout=60)
    else:
        source = json.loads(SOURCE.read_text(encoding='utf-8'))
        package = [build(arm,source) for arm in ('v5','v6')]
        if args.action == 'build':
            print(json.dumps([{k:v for k,v in p.items() if k not in ('files','base_pins')} for p in package],indent=2));return
        output = run(DEPLOY,json.dumps(package,ensure_ascii=False),timeout=300)
    (OUT/(args.action.upper()+'.json')).write_text(output,encoding='utf-8')
    print(output)


if __name__ == '__main__':
    main()
