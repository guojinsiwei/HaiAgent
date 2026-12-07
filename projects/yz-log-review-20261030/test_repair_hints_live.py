"""Paired repair of identical failed verdicts; same saved pictures and cumulative budget."""
from pathlib import Path
import ast,concurrent.futures,json,sys,time
R=Path(__file__).resolve().parent;P=Path('/data/share/lizh639')
sys.path.insert(0,str(R/'KaM-critic-repair-hints-20261030'))
from python.runtime import MeteredClient,parse_json
from python.agent_eval_critic import AgentEvalCritic
from python.suz_agent import repair_feedback as new_feedback

def read(p):return json.loads(p.read_text())
def save(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False,indent=2))
assert not (R/'repair-hints-results.json').exists(),'Do not repeat paid trials silently'
tree=ast.parse((R/'KaM-critic-conditions-20261030/python/suz_agent.py').read_text())
fn=next(x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=='repair_feedback')
ns={'json':json,'parse_json':parse_json}
exec(compile(ast.Module(body=[fn],type_ignores=[]),'<old repair_feedback>','exec'),ns)
old_feedback=ns['repair_feedback']
cfg=read(P/'yz-form-repair-20261030/environments/webarena_verified/model-config.json')
cfg.update(budget_cny=8,max_requests=40,max_seconds=1800,bounded_response_recovery=False,
           max_output_tokens=8192,initial_output_tokens=8192,role_max_tokens=8192,allow_live=True)
cfg['shared_budget']={**cfg['shared_budget'],'bucket':'diagnostic/critic-conditions/20261030','bucket_limit_cny':8}
meter=MeteredClient(cfg,R/'accounting');assert len(meter.calls)==30
errors={'439':'closure must cite executed evidence from these verification checks',
        '147':'audit needs supplied current screenshot'}
rows=[]
def run(task,variant,repeat):
    ctx=read(R/'probe'/task/'new/context.json')
    original=read(R/'probe'/task/'new/response.json')['raw']
    message=(old_feedback if variant=='old_hint' else new_feedback)('critic','verdict',ctx,original,errors[task])
    out=R/'repair-hints'/task/str(repeat)/variant;events=[]
    save(out/'repair-input.json',dict(error=errors[task],hint=message,failed_output=original))
    critic=AgentEvalCritic(cfg,meter,lambda event,data:events.append(dict(event=event,**data)))
    start=time.monotonic()
    try:
        raw,value=critic.evaluate(ctx,ctx['images'],repair=dict(output=original,error=message))
        row=dict(task=task,variant=variant,repeat=repeat,decision=value.get('decision'),verdict=value,
                 seconds=time.monotonic()-start,hint_chars=len(message))
        save(out/'response.json',dict(raw=raw,verdict=value,events=events))
    except BaseException as ex:row=dict(task=task,variant=variant,repeat=repeat,error=type(ex).__name__+': '+str(ex)[:400])
    save(out/'result.json',row);return row
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
    for task,repeat in [('439',1),('147',1),('439',2),('147',2)]:
        variants=['old_hint','new_hint'] if repeat==1 else ['new_hint','old_hint']
        pair=[f.result() for f in [pool.submit(run,task,v,repeat) for v in variants]];rows.extend(pair)
        save(R/'repair-hints-results.json',dict(records=rows,spent=meter.spent,calls=len(meter.calls),finished=False))
        print(json.dumps(dict(task=task,repeat=repeat,decisions={r['variant']:r.get('decision',r.get('error')) for r in pair},spent=meter.spent)),flush=True)
save(R/'repair-hints-results.json',dict(records=rows,spent=meter.spent,calls=len(meter.calls),finished=True))
