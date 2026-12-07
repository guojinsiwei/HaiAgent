"""Bounded repeats of two ambiguous outcomes, same approved data/endpoint/8-CNY bucket."""
from pathlib import Path
import concurrent.futures,json,sys,time
R=Path(__file__).resolve().parent;P=Path('/data/share/lizh639')
sys.path.insert(0,str(R/'KaM-critic-conditions-20261030'))
from python.runtime import MeteredClient
from python.agent_eval_critic import AgentEvalCritic
def read(p):return json.loads(p.read_text())
def save(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False,indent=2))
assert read(R/'probe-results.json')['finished']
assert not (R/'repeat-results.json').exists(),'No silent paid repeats'
cfg=read(P/'yz-form-repair-20261030/environments/webarena_verified/model-config.json')
cfg.update(budget_cny=8,max_requests=32,max_seconds=1800,bounded_response_recovery=False,
           max_output_tokens=8192,initial_output_tokens=8192,role_max_tokens=8192,allow_live=True)
cfg['shared_budget']={**cfg['shared_budget'],'bucket':'diagnostic/critic-conditions/20261030','bucket_limit_cny':8}
meter=MeteredClient(cfg,R/'accounting');assert len(meter.calls)==24
rows=[]
def run(task,variant,repeat):
    ctx=read(R/'probe'/task/variant/'context.json');events=[]
    out=R/'repeats'/task/str(repeat)/variant
    critic=AgentEvalCritic(cfg,meter,lambda name,data:events.append(dict(event=name,**data)))
    start=time.monotonic()
    try:
        raw,value=critic.evaluate(ctx,ctx['images'])
        row=dict(task=task,variant=variant,repeat=repeat,decision=value.get('decision'),verdict=value,
                 seconds=time.monotonic()-start)
        save(out/'response.json',dict(raw=raw,verdict=value,events=events))
    except BaseException as ex:row=dict(task=task,variant=variant,repeat=repeat,error=type(ex).__name__+': '+str(ex)[:300])
    save(out/'result.json',row);return row
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
    for task,repeat in [('269',2),('269',3),('282',2)]:
        variants=['new','old'] if repeat%2==0 else ['old','new']
        pair=[f.result() for f in [pool.submit(run,task,v,repeat) for v in variants]];rows.extend(pair)
        save(R/'repeat-results.json',dict(records=rows,spent=meter.spent,calls=len(meter.calls),finished=False))
        print(json.dumps(dict(task=task,repeat=repeat,decisions={r['variant']:r.get('decision',r.get('error')) for r in pair},spent=meter.spent)),flush=True)
save(R/'repeat-results.json',dict(records=rows,spent=meter.spent,calls=len(meter.calls),finished=True))
