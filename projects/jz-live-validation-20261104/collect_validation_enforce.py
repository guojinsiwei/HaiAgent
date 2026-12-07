"""Collect independent native prefixes without training on validation data."""
from pathlib import Path
import json,os,sys,subprocess,time,io,traceback
R=Path(__file__).resolve().parent;RT=R/'runtime-r3'
B=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz');NODE=str(B/'.venv/bin/node')
sys.path[:0]=[str(RT/'yz_source'),str(B/'OSWorld')]
from python.suz_agent import SUZAgent
from python.run_osworld import run_task
from python.main_workflow_trace import freeze_main_trace
from desktop_env.desktop_env import DesktopEnv
from PIL import Image
out=R/'validation-source-task2-enforce';out.mkdir()
taskfile=B/'OSWorld/evaluation_examples/examples/os/3ce045a0-877b-42aa-8d2c-b4a863336ab8.json'
task=json.loads(taskfile.read_bytes());(out/'task.json').write_bytes(taskfile.read_bytes())
cfg=json.loads((R/'task-1/config.json').read_bytes())
for key in ('collaboration_registry','collaboration_evolution','collaboration_learning'):cfg.pop(key,None)
version=json.loads(subprocess.check_output([NODE,str(RT/'cli.mjs'),'runtime-config','--registry',str(R/'registry-r3'),'--mode','enforce'],text=True))
cfg.update(task_id=task['id'],budget_cny=2,max_steps=12,max_requests=40,max_seconds=1200,
    role_reasoning_effort='low',solver_reasoning_effort='low',
    collaboration_evolution=version['config'],collaboration_source_sha256=json.loads((R/'source-lock-r3.json').read_bytes())['sha256'],
    shared_budget={'path':str(R/'budget.sqlite'),'bucket':'validation','total_limit_cny':10,'bucket_limit_cny':6})
(out/'config.json').write_text(json.dumps(cfg,indent=2))
agent=None;env=None;status={'status':'starting','task_id':task['id'],'learning_disabled':True}
try:
    env=DesktopEnv(provider_name='docker',path_to_vm=str(B/'vm/Ubuntu.qcow2'),action_space='pyautogui',cache_dir=str(out/'cache'),headless=True,screen_size=(1920,1080),require_a11y_tree=False,require_terminal=False,recording_update='off')
    env.provider.container.rename('jz-validation-source-'+str(os.getpid()))
    for attempt in range(45):
        px=list(Image.open(io.BytesIO(env.controller.get_screenshot())).convert('RGB').resize((80,45)).getdata())
        if attempt>=4 and sum(max(p)<16 for p in px)/len(px)<.95 and len(set(px))>64:break
        time.sleep(2)
    else:raise TimeoutError('desktop unavailable')
    agent=SUZAgent(cfg,out,node=NODE)
    result=run_task(agent,env,task,out);status.update(status='finished',result=result)
    status['frozen']=[]
    for entry in sorted((out/'main-workflow-traces').glob('F*')):
        try:freeze_main_trace(out,entry.name,out/('frozen-'+entry.name));status['frozen'].append(entry.name)
        except ValueError:pass
except BaseException as error:
    traceback.print_exc();status.update(status='failed',error=str(error))
finally:
    if agent is not None:agent.close()
    if env is not None:env.close()
    (out/'collection-status.json').write_text(json.dumps(status,indent=2))
print(json.dumps(status))
