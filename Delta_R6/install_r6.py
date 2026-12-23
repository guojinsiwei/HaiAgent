"""Build R6 from the pinned R5.2 payload, in a separate staging root only."""
from pathlib import Path
from hashlib import sha256
from delta2_evo.datasets.build import digest
import json,subprocess
here=Path(__file__).resolve().parent
base=here.parent/'delta-r52-train-20261215-r3p-fix'
def must(b): 
    if not b: raise RuntimeError('staging/source mismatch')
def replace(s,a,b):
    if s.count(a)!=1:raise ValueError(a)
    return s.replace(a,b)
def sha(s):return sha256(s.encode()).hexdigest()
def build():
    must(here.name=='delta-r6-20261216' and here==Path.cwd() and not (here/'campaign.json').exists())
    campaign=json.loads((base/'campaign.json').read_bytes())
    must(digest(campaign)=='466195cb42f084104d3f80e91c008bb68a6a94ad53046e37df05858d2f61d5d1')
    def src(name):
        p=base/name
        must(sha256(p.read_bytes()).hexdigest()==campaign['hashes'][name])
        return p.read_bytes().decode()
    old=campaign['source']
    d=src('frozen_delta/decision.mjs')
    d=replace(d,'  const action=policy[state];',"""  const context=contextOf(s.taskModel,current,Object.values(entry.full.state.evidence));
  const domain=process.env.KZ_APPWORLD==='1'?'appworld':'swegym', program=policy.r6;
  const action=program?r6Choose(program.rules,domain,state,context):policy[state];
  if(program&&(state!==program.state||action!==program.expected||
      Object.keys(context).length!==Object.keys(program.context).length||
      Object.entries(context).some(([k,v])=>v!==program.context[k])))throw Error('R6 fork prediction mismatch');""")
    d=replace(d,'revision:s.revision,action};',"""revision:s.revision,action,context,
    review:program?.review===true,mode:program?.mode??'reference',generation:program?.generation??null};""")
    d=(here/'context.mjs').read_text()+'\n'+d+'\n'+(here/'review.mjs').read_text()
    f=src('frozen_delta/full-integration.mjs')
    f="import {reviewOpportunity,afterReview} from './decision.mjs';\n"+f
    f=replace(f,'    if(!planner.due(clock))return;',"""    const reportR6=(name,detail)=>record(e,name,detail);
    if(!signal?.aborted && s.route && s.usage.requests<requests-1)
      reviewOpportunity(e,clock,background,reportR6);
    if(!planner.due(clock))return;""")
    for marker in ["record(e,'semantic_plan_accepted',{revision:planner.state.revision,active:planner.state.active});",
                   "planner.unavailable(error.message,clock);record(e,'semantic_plan_failed',{error:error.message});"]:
        f=replace(f,marker,marker+'\n      afterReview(e,reportR6);')
    files={p.name:src('frozen_delta/'+p.name) for p in (base/'frozen_delta').glob('*.mjs')}
    must(len(files)==49 and digest({k:sha(s) for k,s in files.items()})==old)
    files.update({'decision.mjs':d,'full-integration.mjs':f})
    h=digest({k:sha(s) for k,s in files.items()})
    loader=replace(src('pair-loader.mjs'),old,h)
    loader=replace(loader,"Object.keys(policy).sort().join(',')!=='rival,solo'||Object.values(policy).some(a=>!['native','deepen','contrast'].includes(a))",
    """!validPolicy(policy,arm,job.benchmark,job.split)""")
    loader=replace(loader,"registerTransport(host,{directory,experiment,task,arm,key,budget,ingress,proxy});",
                   "registerTransport(host,{directory,experiment,task,arm,key,budget,ingress,proxy,prefixOrigin:policy.r6?.origin});")
    loader+="""\nfunction validPolicy(policy,arm,domain,split) {
  const actions=['native','contrast','deepen'], keys=Object.keys(policy).sort().join(',');
  if(!actions.includes(policy.solo)||!actions.includes(policy.rival))return false;
  if(keys==='rival,solo')return true;
  const p=policy.r6;
  if(keys!=='r6,rival,solo'||arm!=='child'||split!=='train'||!p||
      !['control','transfer','learned'].includes(p.mode)||!['solo','rival'].includes(p.state)||
      !p.context||typeof p.review!=='boolean'||policy[p.state]!==p.expected||
      ![p.generation,p.origin?.experiment,p.origin?.state_sha256,p.origin?.prefix_sha256].every(v=>/^[a-f0-9]{64}$/.test(v))||
      !Array.isArray(p.rules)||p.rules.length>2)return false;
  return p.rules.every(r=>r.domain===domain&&r.state===p.state&&['deepen','contrast'].includes(r.action)&&
    Object.keys(r.when).length===1&&Object.keys(r.when).every(k=>Object.hasOwn(p.context,k)));
}
"""
    # Origin binds all three original identities. The new ledger always has its own experiment ID.
    pf=replace(src('prefix.mjs'),'          validate(data,config,denied);',"""          const origin=config.prefixOrigin;
          if(origin)check(origin.experiment===data.experiment&&origin.prefix_sha256===data.prefix_sha256&&
            origin.state_sha256===data.state_sha256,'training_origin');
          validate(data,origin?{...config,experiment:origin.experiment}:config,denied);""")
    pf=replace(pf,'...identity,verified:true,','...identity,origin:config.prefixOrigin,verified:true,')
    # Older tapes used raw glob (R1 also used raw grep). Accept only byte-identical
    # original output on this path. The full original state hash remains mandatory.
    pf=replace(pf,'const state=forkState(log,data.tape,denied);',"""const state=forkState(log,data.tape,denied);
          if(config.prefixOrigin && hash(state)!==data.state_sha256){
            const receipts=log.rows('outcome').map(r=>r.evidence);
            for(const [index,row] of state.observations.entries()){
              const old=data.state.observations[index],raw=receipts.find(r=>r.id===row.id);
              if(!['glob','grep'].includes(row.tool)||!raw||!old||raw.tool!==row.tool)continue;
              if(hash(raw.stdout)===old.stdout_sha256)row.stdout_sha256=hash(raw.stdout);
            }
          }
          if(hash(state)!==data.state_sha256)publish(directory,'r6-mismatch',{fields:Object.keys(state).filter(k=>hash(state[k])!==hash(data.state[k]))});""")
    for name,s in {'frozen_delta/decision.mjs':d,'frozen_delta/full-integration.mjs':f,'pair-loader.mjs':loader,
                   'adapter.py':replace(src('adapter.py'),old,h),'prefix.mjs':pf}.items():
        p=here/name
        must(p.resolve()==p and p.stat().st_nlink==1)
        p.write_text(s)
        if name.endswith('.mjs'):subprocess.run([str(here/'assets/node/bin/node'),'--check',name],check=True)
    must(digest({p.name:sha(p.read_bytes().decode()) for p in (here/'frozen_delta').glob('*.mjs')})==h)
    print('BUILT',h)
if __name__=='__main__':build()
