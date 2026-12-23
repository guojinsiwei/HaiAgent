"""Adapt a pinned copy of the actual R5.2 worker for two official train splits."""
from pathlib import Path
import shutil,hashlib,json,os
from delta2_evo.datasets.build import digest

D=Path.cwd()
BASE=D.parent/'swev-delta-r52-20261215'
PARENT='94114b80ccc3c1d42f33bc75f418c7a045754f54f188b9cd72b7c7677c5d3b9d'
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def replace(s,a,b):
    if s.count(a)!=1:raise ValueError(a)
    return s.replace(a,b)
def main():
    if D.name!='delta-r52-train-20261215-r3' or (D/'campaign.json').exists():raise ValueError('not a fresh training directory')
    protocol=json.loads((BASE/'protocol.json').read_bytes())
    assert protocol.pop('experiment')==PARENT and digest(protocol)==PARENT
    for path,h in protocol['hashes'].items():
        assert sha(BASE/path)==h,path
    src=D/'frozen_delta'
    assert digest({p.name:sha(p) for p in (BASE/'frozen_delta').glob('*.mjs')})==protocol['arms']['delta']
    shutil.copytree(BASE/'frozen_delta',src,dirs_exist_ok=True)
    shutil.copyfile(BASE/'pair-stream.mjs',D/'pair-stream.mjs')
    shutil.copyfile('decision.mjs',src/'decision.mjs')
    p=src/'plugin.mjs'
    body="import {firstDecision} from './decision.mjs';\n"+p.read_text()
    a='    const probe=planner.evolution?.probe({'
    body=replace(body,a,"""    const fork=firstDecision(entry,input.trainingPolicy);
    if(fork){
      if(fork.text)messages.push(createUserMessage({content:[{type:'text',text:fork.text}],
        source:{kind:'kz-branch',form:'notice',summary:'Initial route experiment'}}));
      persist(entry,'train_decision',fork.detail);
    }
"""+a)
    p.write_text(body)
    h=digest({f.name:sha(f) for f in src.glob('*.mjs')})
    count=len(list(src.glob('*.mjs')))
    s=(BASE/'pair-loader.mjs').read_text()
    s=replace(s,"const frozen=arm==='delta';","const frozen=true,app=job.benchmark==='appworld';")
    s=s.replace("!=='/testbed'","!==(process.env.KZ_APPWORLD==='1'?'/app':'/testbed')")
    s=replace(s,protocol['arms']['delta'],h)
    s=replace(s,"!frozen||!task.startsWith('sweverified:')||job.benchmark!=='sweverified'","!['parent','child'].includes(arm)||!['appworld','swegym'].includes(job.benchmark)||!task.startsWith(job.benchmark+':')")
    s=replace(s,"process.env.KZ_APPWORLD!=='0'","process.env.KZ_APPWORLD!==(app?'1':'0')")
    s=replace(s,'frozen?48:56','frozen?%d:56'%count)
    s=replace(s,"policyId!=='599604859c1002a82e435855971b2f4f3c5aafd7e3c27f298fa59ab2b24cd12f'", "Object.keys(policy).sort().join(',')!=='rival,solo'||Object.values(policy).some(a=>!['native','deepen','contrast'].includes(a))")
    s=replace(s,'const config={...profile,','const config={...profile,trainingPolicy:policy,')
    s=replace(s,'policyId:frozen?null:policyId','policyId')
    s=replace(s,'policy:frozen?null:policy','policy')
    (D/'pair-loader.mjs').write_text(s)
    s=(BASE/'pair_solver.py').read_text()
    s=s[:s.index('SOURCES =')]+"SOURCE = '"+h+"'\n"+s[s.index('WORKER ='):]
    s=s[:s.index('def job_for(')]+s[s.index('def checked('):]
    s=s[:s.index('def _run(')]
    s=replace(s,"frozen = job['arm']=='delta'","frozen = True")
    s=replace(s,'    (host/\'transport.mjs\').write_text',"""    if 'const guard=createResponsesGuard({...config,maxRequests:profile.maxRequests});' not in prelude:
        raise RuntimeError('transport changed')
    shutil.copyfile(ROOT/'prefix.mjs',host/'prefix.mjs')
    shutil.copyfile(ROOT/'scout.mjs',host/'scout.mjs')
    scout="ctx.on('tools/execute',async(_,next)=>{"
    marker="    return next();\\n  });\\n  ctx.on('llm/stream'"
    if prelude.count(scout)!=1 or prelude.count(marker)!=1 or prelude.count('const scope={role,number:++number};')!=1:
        raise RuntimeError('scouting adapter changed')
    prelude="import {scoutReceipt} from './scout.mjs';\\n"+prelude.replace(scout,
        "let surveying=true;ctx.on('tools/execute',async(exec,next)=>{").replace(marker,
        "    const raw=await next();return surveying?scoutReceipt(config.directory,exec,raw):raw;\\n  });\\n  ctx.on('llm/stream'").replace(
        'const scope={role,number:++number};',"if(role==='semantic_planner')surveying=false;const scope={role,number:++number};")
    prelude="import {wrapPrefix} from './prefix.mjs';import {reconnaissanceAction} from '../src/semantic-planner.mjs';\\n"+prelude.replace(
        'const guard=createResponsesGuard({...config,maxRequests:profile.maxRequests});',
        'const guard=wrapPrefix(config,createResponsesGuard({...config,maxRequests:profile.maxRequests}),gptRequestScope,{blocked:c=>!reconnaissanceAction(c)});')
    (host/'transport.mjs').write_text""")
    s=replace(s,"arm !== 'delta'","!['parent','child'].includes(arm)")
    (D/'adapter.py').write_text(s)
    s=(BASE/'pair-check.mjs').read_text().replace("const delta=arm==='delta';","const delta=true;").replace("['delta','r43']","['parent','child']")
    (D/'pair-check.mjs').write_text(s)
    # The host charges the replayed prefix against all branch limits. It is never billed twice.
    gate=(BASE/'delta2_evo/deployment/gate.py').read_text()
    gate=replace(gate,'if len(s.seen)>=400','if len(s.seen)+s.prefix_requests>=400')
    gate=replace(gate,'s.spent=0;s.offline=offline',"""s.spent=job['prefix_spent'];s.prefix_requests=job['prefix_requests'];s.offline=offline""")
    gate=replace(gate,'            if len(s.seen)+s.prefix_requests',"""            if s.prefix_requests and not (s.audit/'prefix-proof.json').is_file():raise ValueError('prefix not matched')
            if len(s.seen)+s.prefix_requests""")
    gate=replace(gate,'s.spent=job','s.audit=out;s.spent=job')
    (D/'delta2_evo/deployment/gate.py').write_text(gate)
    launch=(BASE/'delta2_evo/deployment/launch.py').read_text()
    launch=replace(launch,'(50 if offline else 7200)',"(50 if offline else 7200-job['prefix_seconds'])")
    (D/'delta2_evo/deployment/launch.py').write_text(launch)
    print('source',h,'modules',count)
if __name__=='__main__':
    os.umask(0o077)
    main()
