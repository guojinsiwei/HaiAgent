from pathlib import Path
import json
import sys
import time

root=Path(__file__).parent;settings=json.loads((root/'settings.json').read_text())
sys.path[:0]=settings['pythonpath']
from lite_worker import create_environment

class NoModel:
    def complete(self,*args):raise RuntimeError('preflight forbids model judge')

tasks=json.loads((root/'prepared/plan.json').read_text())['tasks']
task=next(t for t in tasks if t['split']=='development'
    and t['environment_task']['official_task']['eval']['eval_types']==['string_match']
    and not t['environment_task']['official_task']['eval']['reference_answers'].get('fuzzy_match'))
started=time.time();env=create_environment(root,task,'baseline',client=NoModel())
try:
    frame=env.reset()['screenshot'];env.step('pyautogui.click(5,5)')
    (root/('preflight-'+sys.argv[1]+'.png')).write_bytes(frame)
    env.finish({'type':'done','answer':'deliberately wrong answer 1298347'})
    negative=env.evaluate()
    ref=task['environment_task']['official_task']['eval']['reference_answers']
    answer=ref.get('exact_match') or ' '.join(ref.get('must_include',[]))
    if isinstance(answer,list):answer=' '.join(answer)
    env.trajectory[-1]=env.actions.create_stop_action(answer)
    positive=float(env.evaluator(env.trajectory,str(env.config_file),env.env.page))
    assert negative==0 and positive==1,(negative,positive)
    receipt=dict(status='passed',host=sys.argv[1],task_id=task['task_id'],seconds=time.time()-started,
                 actual_browser_action=1,model_calls=0,official_negative=negative,official_positive=positive,
                 note='Integration probe on a declared development case, excluded from experiment results.')
    (root/('preflight-'+sys.argv[1]+'.json')).write_text(json.dumps(receipt,indent=2))
    print(json.dumps(receipt),flush=True)
finally:env.close()
