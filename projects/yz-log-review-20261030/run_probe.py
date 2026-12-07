"""Paired paid Critic-only inference on frozen evidence; no browser/GUI actions."""
from pathlib import Path
import concurrent.futures,copy,hashlib,json,os,subprocess,sys,time

ROOT=Path(__file__).resolve().parent;P=Path('/data/share/lizh639')
OLD=ROOT/'KaM-protocol-units-20261030';NEW=ROOT/'KaM-critic-conditions-20261030'
sys.path.insert(0,str(NEW))
from python.runtime import MeteredClient,RunStop
from python.agent_eval_critic import AgentEvalCritic

def read(p):return json.loads(p.read_text())
def save(p,d):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(d,ensure_ascii=False,indent=2))
assert not (ROOT/'probe-results.json').exists(),'Existing test results: do not silently repeat paid calls'
assert not (ROOT/'accounting/cost-ledger.jsonl').exists(),'Existing test ledger: reconcile before resuming'
idx=read(ROOT/'snapshot/index.json');cases=[]
success=['244','439','782','492','636','690','693','707']
diagnostic=['269','282','147','115']
for task in success+diagnostic:
    row=next(x for x in idx if x['selected'] and x['task']==task)
    assert Path(row['source']).is_relative_to(P)
    cases.append(dict(task=task,source=row['source'],snapshot=ROOT/'snapshot'/row['local']/'controller.json',
                      group='retained_success' if task in success else 'diagnostic_gap'))
cfg=read(P/'yz-form-repair-20261030/environments/webarena_verified/model-config.json')
# Use original total cap and a separate bounded diagnostic bucket, never raise old task limits.
cfg.update(budget_cny=8,max_requests=32,max_seconds=3600,bounded_response_recovery=False,
           max_output_tokens=8192,initial_output_tokens=8192,truncation_recovery_tokens=8192,
           role_max_tokens=8192,allow_live=True)
cfg['shared_budget']={**cfg['shared_budget'],'bucket':'diagnostic/critic-conditions/20261030',
                      'bucket_limit_cny':8}
if cfg.get('provider_hold_file') and Path(cfg['provider_hold_file']).exists():
    raise SystemExit('Existing provider hold; no test calls started')
save(ROOT/'probe-plan.json',dict(tasks=[{k:str(v) for k,v in x.items()} for x in cases],
    models=dict(role=cfg['role_model'],solver=cfg['solver_model']),max_requests=32,budget_cny=8,
    shared_total_cap=cfg['shared_budget']['total_limit_cny'],
    scope='Critic-only saved-evidence paired inference, no GUI, original results unchanged',
    response_tokens=8192,full_episode_rerun=False,started=time.time()))
meter=MeteredClient(cfg,ROOT/'accounting');records=[]

def run(case,variant):
    out=ROOT/'probe'/case['task']/variant;out.mkdir(parents=True,exist_ok=True)
    code=OLD if variant=='old' else NEW
    result=subprocess.run(['node',str(ROOT/'prepare_probe.mjs'),str(code),case['source'],str(out),str(case['snapshot'])],
                          capture_output=True,text=True,timeout=120)
    if result.returncode:return dict(task=case['task'],variant=variant,error='context preparation failed',detail=result.stderr[-1200:])
    context=read(out/'context.json');events=[]
    critic=AgentEvalCritic(cfg,meter,lambda name,data:events.append(dict(event=name,**data)))
    start=time.monotonic()
    try:
        raw,verdict=critic.evaluate(context,context['images'])
        row=dict(task=case['task'],variant=variant,group=case['group'],decision=verdict.get('decision'),
            verdict=verdict,seconds=time.monotonic()-start,frames=[f['id'] for f in context['images']],
            payload_sha256=hashlib.sha256(json.dumps(context['payload'],sort_keys=True).encode()).hexdigest())
        save(out/'response.json',dict(raw=raw,verdict=verdict,events=events))
    except BaseException as ex:
        row=dict(task=case['task'],variant=variant,group=case['group'],error=type(ex).__name__+': '+str(ex)[:300],
                 seconds=time.monotonic()-start)
        save(out/'error.json',row)
    save(out/'result.json',row)
    return row

# Alternate which prompt runs first to reduce ordering bias. Each pair has identical evidence.
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
    for i,case in enumerate(cases):
        variants=['old','new'] if i%2==0 else ['new','old']
        futures=[pool.submit(run,case,v) for v in variants]
        pair=[f.result() for f in futures];records.extend(pair)
        save(ROOT/'probe-results.json',dict(records=records,spent=meter.spent,calls=len(meter.calls),time=time.time()))
        print(json.dumps(dict(task=case['task'],decisions={r['variant']:r.get('decision',r.get('error')) for r in pair},
                              spent=meter.spent,calls=len(meter.calls))),flush=True)
        if any('budget' in r.get('error','').lower() for r in pair):break
save(ROOT/'probe-results.json',dict(records=records,spent=meter.spent,calls=len(meter.calls),time=time.time(),finished=True))
