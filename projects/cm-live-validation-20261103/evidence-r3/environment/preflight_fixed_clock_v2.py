"""Two independent native OSWorld resets; zero model calls and no benchmark solving."""
from pathlib import Path
import hashlib
import io
import json
import os
import signal
import sys
import time
import traceback

BASE = Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')
OUT = Path('/data/share/lizh639/cm-live-validation-20261103/environment/native-preflight-4')
TASK_ID = 'a4d98375-215b-4a4d-aee9-3d4370fccc41'
TASK = BASE/'OSWorld/evaluation_examples/examples/os'/f'{TASK_ID}.json'
VM = BASE/'vm/Ubuntu.qcow2'
sys.path.insert(0, str(BASE/'OSWorld'))
OUT.mkdir(parents=True, exist_ok=False)
os.chdir(OUT)

def sha(data): return hashlib.sha256(data).hexdigest()
def save(name, value): (OUT/name).write_text(json.dumps(value, indent=2)+'\n')
def abort(_signum, _frame): raise TimeoutError('native preflight timeout')
signal.signal(signal.SIGALRM, abort)
signal.alarm(1000)
original_task_bytes=TASK.read_bytes();task=json.loads(original_task_bytes)
clock_setup=[{'type':'execute','parameters':{
    'command':['bash','-lc',"echo '{CLIENT_PASSWORD}' | sudo -S sh -c \"timedatectl set-ntp false && date -u -s '2026-11-03 12:00:00'\""]}},
    {'type':'execute_with_verification','parameters':{
    'command':['true'],
    'verification':{'command_success':'test "$(date -u +%Y-%m-%dT%H:%M)" = "2026-11-03T12:00"'},
    'max_wait_time':10,'check_interval':0.5}}]
task['config']=clock_setup+task['config']
task_bytes=(json.dumps(task,indent=2)+'\n').encode()
(OUT/'task-original.json').write_bytes(original_task_bytes)
(OUT/'task.json').write_bytes(task_bytes)
stat=VM.stat()
report={'task_id':TASK_ID,'task_sha256':sha(task_bytes),'original_task_sha256':sha(original_task_bytes),'added_setup':clock_setup,
        'selection':'No network/download setup, explicit false initial setting, exact-match official gsettings evaluator; selected without consulting task scores.',
        'vm':{'path':str(VM),'size':stat.st_size,'mtime_ns':stat.st_mtime_ns,'mount_mode':'read-only upstream DockerProvider'},
        'model_calls':0,'paid_cost_cny':0,'runs':[],'started':time.time()}
save('status.json',report)
try:
    from desktop_env.desktop_env import DesktopEnv
    from PIL import Image
    def ready(env, index, stage):
        observations=[];previous=None;stable=0;started=time.monotonic()
        for count in range(60):
            image=env.controller.get_screenshot()
            sample=Image.open(io.BytesIO(image)).convert('RGB').resize((160,90))
            values=list(sample.getdata());black=sum(max(px)<16 for px in values)/len(values)
            valid=black<0.95 and len(set(values))>64
            signature=sha(image)
            stable=stable+1 if valid and signature==previous else 0
            observations.append({'elapsed':time.monotonic()-started,'sha256':signature,'black_fraction':black,'colors':len(set(values)),'valid':valid,'consecutive_stable':stable})
            if valid and stable>=2 and time.monotonic()-started>=8:
                save(f'readiness-{index}-{stage}.json',observations);return image
            previous=signature;time.sleep(2)
        save(f'readiness-{index}-{stage}.json',observations)
        raise TimeoutError('desktop image failed visible and stable preflight')
    for index in range(2):
        env=None;row={'index':index,'status':'starting'};report['runs'].append(row);save('status.json',report)
        try:
            env=DesktopEnv(provider_name='docker',path_to_vm=str(VM),action_space='pyautogui',
                cache_dir=str(OUT/f'cache-{index}'),screen_size=(1920,1080),headless=True,
                require_a11y_tree=False,require_terminal=False,recording_update='off')
            row['container_id']=env.provider.container.id
            env.provider.container.rename(f'cm-native-preflight-{index}-{os.getpid()}')
            row['container_name']=env.provider.container.name
            row['mounts']=[{k:m.get(k) for k in ('Source','Destination','RW')} for m in env.provider.container.attrs.get('Mounts',[])]
            assert any(m['Source']==str(VM) and m['RW'] is False for m in row['mounts'])
            row['status']='waiting_before_reset';save('status.json',report)
            ready(env,index,'before-reset')
            row['status']='resetting';save('status.json',report)
            obs=env.reset(task_config=task)
            (OUT/f'raw-reset-{index}.png').write_bytes(obs['screenshot'])
            image=ready(env,index,'after-reset');(OUT/f'initial-{index}.png').write_bytes(image)
            row['initial_sha256']=sha(image);row['initial_bytes']=len(image)
            row['initial_official_score']=env.evaluate()
            assert row['initial_official_score']==0, 'setup did not establish unmet task'
            row['gui_actions_after_setup']=0
            row['status']='complete'
        except BaseException as error:
            row.update(status='error',error_type=type(error).__name__,error=str(error)[:1200])
            raise
        finally:
            if env is not None:
                env.close();row['container_closed']=True
            save('status.json',report)
    report['initial_images_equal']=report['runs'][0]['initial_sha256']==report['runs'][1]['initial_sha256']
    report['status']='complete'
except BaseException as error:
    report.update(status='error',error_type=type(error).__name__,error=str(error)[:1200])
    traceback.print_exc()
finally:
    report['finished']=time.time();save('status.json',report)
    print(json.dumps(report))
