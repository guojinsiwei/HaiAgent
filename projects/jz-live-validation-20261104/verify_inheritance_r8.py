"""New native task loads only a genuinely promoted version; two-action smoke."""
from pathlib import Path
import json,sys,subprocess,time,io,hashlib
R=Path(__file__).resolve().parent;RT=R/'runtime-r8'
B=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz');NODE=str(B/'.venv/bin/node')
sys.path[:0]=[str(RT/'yz_source'),str(B/'OSWorld')]
from python.suz_agent import SUZAgent
from python.run_osworld import run_task
from desktop_env.desktop_env import DesktopEnv
from PIL import Image
reg=json.loads((R/'registry-r8/experience-store.json').read_bytes())
active=reg['versions'][reg['active']]
assert reg['history'][-1]['action']=='promote','No unvalidated candidate may be used'
assert active['parent'] and active['workflow']!=reg['versions'][active['parent']]['workflow']
assert reg['reports'][reg['history'][-1]['report_id']]['eligible'] is True
out=R/'inheritance-new-task-r8';out.mkdir()
taskpath=B/'OSWorld/evaluation_examples/examples/os/bedcedc4-4d72-425e-ad62-21960b11fe0d.json'
task=json.loads(taskpath.read_bytes());assert task['id'] not in active['training_tasks']
(out/'task.json').write_bytes(taskpath.read_bytes())
cfg=json.loads((R/'workflow-evaluation-r8/model-config.json').read_bytes())
cfg.update(task_id=task['id'],max_steps=2,max_requests=20,max_seconds=600,budget_cny=1.5,
    shared_budget={'path':str(R/'budget.sqlite'),'bucket':'inheritance','total_limit_cny':10,'bucket_limit_cny':1.5})
(out/'base-config.json').write_text(json.dumps(cfg,indent=2))
subprocess.run([NODE,str(RT/'cli.mjs'),'prepare','--registry',str(R/'registry-r8'),'--base-config',str(out/'base-config.json'),
    '--out',str(out/'config.json'),'--mode','enforce','--learn','no'],check=True,capture_output=True)
cfg=json.loads((out/'config.json').read_bytes());agent=None;env=None
try:
    env=DesktopEnv(provider_name='docker',path_to_vm=str(B/'vm/Ubuntu.qcow2'),action_space='pyautogui',cache_dir=str(out/'cache'),headless=True,screen_size=(1920,1080),require_a11y_tree=False,require_terminal=False,recording_update='off')
    env.provider.container.rename('jz-inheritance-'+str(__import__('os').getpid()))
    for i in range(45):
        px=list(Image.open(io.BytesIO(env.controller.get_screenshot())).convert('RGB').resize((80,45)).getdata())
        if i>=4 and sum(max(p)<16 for p in px)/len(px)<.95 and len(set(px))>64:break
        time.sleep(2)
    else:raise TimeoutError('desktop unavailable')
    agent=SUZAgent(cfg,out,node=NODE);result=run_task(agent,env,task,out)
    state=json.loads((out/'controller.json').read_bytes())
    loaded=state['collaborationEvolution'];assert loaded['version_id']==active['policy_id']
    assert loaded['workflow']==active['workflow']
    added={n['id'] for n in active['workflow']['nodes']}-{n['id'] for n in reg['versions'][active['parent']]['workflow']['nodes']}
    visited=[e.get('node_id') for e in state['events'] if e.get('node_id') in added]
    proof={'inherited':True,'registry_version':reg['active'],'policy_id':loaded['version_id'],'task_id':task['id'],
        'new_nodes_visited':visited,'gui_batches':result['executed_batches'],
        'purpose':'two-action version/graph inheritance smoke, not a complete-task benefit evaluation'}
    (out/'inheritance-proof.json').write_text(json.dumps(proof,indent=2));print(json.dumps(proof))
finally:
    if agent is not None:agent.close()
    if env is not None:env.close()
