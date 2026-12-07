"""Parse recorded proposals; never execute GUI operations or call a model."""
from pathlib import Path
import importlib.util,json,re
R=Path(__file__).parent
def module(name):
    spec=importlib.util.spec_from_file_location('audit_'+name,R/'evidence'/(name+'.py'))
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
normalizer=module('gui_normalize');answer=module('answer_artifact')
d=json.loads((R/'deep-analysis.json').read_text(encoding='utf-8'));trials=[]
for key,c in d['cases'].items():
    if not key.startswith('yz-frame-repair-'):continue
    for x in c['solver_rejections']:
        if x['reason']!='Only local GUI literal assignments available':continue
        blocks=re.findall(r'```(?:python|code)?\s*\n(.*?)```',x['preceding'],re.S)
        code=blocks[-1];clean=re.sub(r'^\s*pyautogui\.PAUSE\s*=\s*0\.5\s*\n','',code,flags=re.M)
        def result(s):
            try:return dict(accepted=True,lowered=normalizer.normalize_code(s))
            except ValueError as ex:return dict(accepted=False,error=str(ex))
        trials.append(dict(task=key,index=x['index'],original=result(code),without_pause_assignment=result(clean)))
completion=[]
for key,c in d['cases'].items():
    if not c['instruction'] or not key.split('/')[-1].startswith('0f84'):continue
    for x in c['solver_rejections']:
        if 'FINAL_ANSWER_JSON' not in x['reason']:continue
        try:p=answer.proposed_answer(x['preceding']);status=dict(parsed=p)
        except ValueError as ex:status=dict(error=str(ex))
        completion.append(dict(index=x['index'],logged_error=x['reason'],replay=status))
out=dict(pause_trials=trials,pause_trials_n=len(trials),
         original_rejected=sum(not x['original']['accepted'] for x in trials),
         accepted_without_pause=sum(x['without_pause_assignment']['accepted'] for x in trials),
         completion_trials=completion,models_called=0,gui_actions_executed=0)
(R/'replay-results.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in out.items() if k not in ['pause_trials','completion_trials']},indent=2))
