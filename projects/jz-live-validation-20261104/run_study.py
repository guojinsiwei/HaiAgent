"""Isolated JZ real-task smoke study; all paid requests share a new 10 CNY ledger."""
from pathlib import Path
import json,os,sqlite3,subprocess,sys,time,traceback
R=Path(__file__).resolve().parent
BASE=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')
OLD=Path('/data/share/lizh639/cm-live-validation-20261103')
NODE=str(BASE/'.venv/bin/node')
sys.path[:0]=[str(R/'runtime/yz_source'),str(BASE/'OSWorld')]
from python.suz_agent import SUZAgent
from python.run_osworld import run_task
from python.main_workflow_trace import freeze_main_trace
from desktop_env.desktop_env import DesktopEnv
from PIL import Image
import io
def save(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n')
def cli(*args):return json.loads(subprocess.check_output([NODE,str(R/'runtime/cli.mjs'),*args],text=True))
def budget():
    if not (R/'budget.sqlite').exists():return []
    with sqlite3.connect('file:'+str(R/'budget.sqlite')+'?mode=ro',uri=True) as db:
        return [dict(status=s,calls=n,cny=c) for s,n,c in db.execute('select status,count(*),sum(charge) from calls group by status')]
assert json.loads((R/'authorization.json').read_bytes())['budget_cny']==10
assert not (R/'live-status.json').exists(),'No unattended resume'
assert not (R/'USER-STOP.json').exists()
status={'name':'JZ','status':'preparing','budget_limit_cny':10,'results':[],'started':time.time()}
save(R/'live-status.json',status)
try:
    identity=cli('lock');save(R/'deployed-source-lock.json',identity)
    assert identity['sha256']==json.loads((R/'source-lock.json').read_bytes())['sha256']
    cli('init','--registry',str(R/'registry'),'--main-workflow','yes')
    # Select by setup/instruction only; no historic score or model output is consulted.
    tasks=[BASE/'OSWorld/evaluation_examples/examples/os/a4d98375-215b-4a4d-aee9-3d4370fccc41.json']
    for path in sorted((BASE/'OSWorld/evaluation_examples/examples/os').glob('*.json')):
        task=json.loads(path.read_bytes());text=task.get('instruction','').lower()
        if path!=tasks[0] and any(s in text for s in ('hidden','clock','24-hour','double-click','single click')) and not any(s in text for s in ('download','install','internet','website','network')):
            tasks.append(path);break
    save(R/'selection.json',{'tasks':[json.loads(p.read_bytes()) for p in tasks],'basis':'Known local OS setting task plus first lexical hidden-files/clock task without network dependency; no scores consulted'})
    if os.environ.get('JZ_ONLY_TASK'):
        tasks=[BASE/'OSWorld/evaluation_examples/examples/os'/(os.environ['JZ_ONLY_TASK']+'.json')]
        save(R/'selection.json',{'tasks':[json.loads(p.read_bytes()) for p in tasks],'basis':'Local display accessibility setting selected from task instructions without consulting historic scores'})
    for index,path in enumerate(tasks):
        if (R/'USER-STOP.json').exists():break
        totals=budget()
        if any(x['status']!='settled' for x in totals):raise RuntimeError('unsettled reservation; no further request')
        if sum(x['cny'] for x in totals)>=8:break
        task=json.loads(path.read_bytes());out=R/os.environ.get('JZ_TASK_LABEL','task-'+str(index+1));out.mkdir()
        save(out/'task.json',task)
        cfg=json.loads((OLD/'task-model-config.json').read_bytes())
        for key in ('provider_key_file','api_key','collaboration_evolution','collaboration_registry','collaboration_learning'):
            cfg.pop(key,None)
        cfg.update(task_id=task['id'],allow_live=True,mode='suz',structured_context=True,adaptive_recovery=True,active_verification=True,
            budget_cny=4,max_requests=70,max_steps=18,max_seconds=1200,max_output_tokens=32768,transport_recoveries=0,
            api_key_env='SUZ_API_KEY',monetary_limits_disabled=False,provider_hold_file=str(R/'provider-hold.json'),
            transport_gate_directory=str(R/'control/transport'),controller_gate_directory=str(R/'control/controller'),
            shared_budget={'path':str(R/'budget.sqlite'),'bucket':'real_tasks','total_limit_cny':10,'bucket_limit_cny':8})
        save(out/'base-config.json',cfg)
        cli('prepare','--registry',str(R/'registry'),'--base-config',str(out/'base-config.json'),'--out',str(out/'config.json'),'--mode','enforce','--learn','yes')
        cfg=json.loads((out/'config.json').read_bytes())
        cfg['collaboration_learning']['max_output_tokens']=8192
        save(out/'config.json',cfg);agent=None;env=None
        status.update(status='running',current_task=task['id']);save(R/'live-status.json',status)
        try:
            env=DesktopEnv(provider_name='docker',path_to_vm=str(BASE/'vm/Ubuntu.qcow2'),action_space='pyautogui',cache_dir=str(out/'cache'),headless=True,screen_size=(1920,1080),require_a11y_tree=False,require_terminal=False,recording_update='off')
            env.provider.container.rename('jz-real-'+str(index+1)+'-'+str(os.getpid()))
            save(out/'container.json',{'id':env.provider.container.id,'name':env.provider.container.name})
            for attempt in range(45):
                image=Image.open(io.BytesIO(env.controller.get_screenshot())).convert('RGB').resize((80,45))
                pixels=list(image.getdata())
                if attempt>=4 and sum(max(p)<16 for p in pixels)/len(pixels)<.95 and len(set(pixels))>64:break
                time.sleep(2)
            else:raise TimeoutError('desktop unavailable before task reset')
            agent=SUZAgent(cfg,out,node=NODE)
            result=run_task(agent,env,task,out)
            status['results'].append(result)
        finally:
            if agent is not None:agent.close()
            if env is not None:env.close()
        for entry in sorted((out/'main-workflow-traces').glob('F*')):
            try:freeze_main_trace(out,entry.name,out/('frozen-'+entry.name))
            except ValueError:pass
        status['accounting']=budget();save(R/'live-status.json',status)
    status['status']='finished_real_task_stage'
except BaseException as error:
    status.update(status='stopped',error_type=type(error).__name__,error=str(error)[:600]);traceback.print_exc()
finally:
    status.update(accounting=budget(),finished=time.time());save(R/'live-status.json',status)
print(json.dumps(status,ensure_ascii=False))
