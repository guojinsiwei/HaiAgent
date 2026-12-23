"""Reproducible overlay on the verified, isolated R6.1.1 copy."""
from hashlib import sha256
from pathlib import Path
import os
import json
import subprocess
from stage import SOURCE, TARGET, runtime, CAMPAIGN
from delta2_evo.datasets.build import digest

def replace(body, old, new):
    if body.count(old) != 1:
        raise RuntimeError("ambiguous patch: "+old[:70])
    return body.replace(old, new)

def build():
    os.umask(0o077)
    assert Path.cwd() in (TARGET,TARGET.with_name("delta-r71-20261216"))
    assert not any(Path(x).exists() for x in ('campaign.json','runs','HOLD'))
    origin=json.loads(Path('stage-origin.json').read_bytes())
    assert origin['campaign']==CAMPAIGN and origin['origin']==str(SOURCE)
    tree,_=runtime(SOURCE)
    def src(name):
        return tree[name].decode().replace('\r\n','\n')
    def write(name,body):
        p=Path(name)
        if p.resolve()!=Path.cwd()/name or p.exists() and p.stat().st_nlink!=1:
            raise RuntimeError('shared path')
        p.write_text(body)
        if p.suffix=='.mjs':
            subprocess.run(['assets/node/bin/node','--check',name],check=True)
    for module in ['semantic.mjs','explore.mjs']:
        write('frozen_delta/'+module,Path(module).read_text())

    d=src('frozen_delta/decision.mjs')
    d=replace(d,"program?r6Choose(program.rules,domain,state,context):policy[state]",
              "program?.r7?program.expected:program?r6Choose(program.rules,domain,state,context):policy[state]")
    d=replace(d,'text:instructions[action]',"text:program?.r7?'':instructions[action]")
    write('frozen_delta/decision.mjs',d)
    f=src('frozen_delta/full-integration.mjs')
    f="import {reconsider,concluded} from './explore.mjs';\n"+f
    f=replace(f,'      reviewOpportunity(e,clock,background,reportR6);',
              '''      if(input.trainingPolicy?.r6?.r7)reconsider(e,clock,background,reportR6);
      else reviewOpportunity(e,clock,background,reportR6);''')
    f=replace(f,'planner.active().memory_use=memoryUse;',"""planner.active().memory_use=memoryUse;
      concluded(planner.state,answer,reportR6);""")
    f=replace(f,'  return { beforeStep, refresh, metadata, internalCalls,',"""  return { beforeStep, refresh, metadata, internalCalls,
    async predictR7(entry,system,data,signal) {
      const s=entry.full.state;
      if(signal?.aborted || !s.route || s.usage.requests>=requests-1)return {abstain:true};
      try { return await role(entry,'semantic_planner',system,data,signal); }
      catch(error) {
        // An unusable but fully settled text is an abstention. Network, budget,
        // termination and ledger errors retain native engineering handling.
        if(error instanceof SyntaxError || error.message==='role JSON object required')
          return {abstain:true};
        throw error;
      }
    },""")
    write('frozen_delta/full-integration.mjs',f)
    p=src('frozen_delta/plugin.mjs')
    p="import {decide,propose} from './explore.mjs';\n"+p
    p=replace(p,"    const fork=firstDecision(entry,input.trainingPolicy);","""    const fork=firstDecision(entry,input.trainingPolicy);
    const option=input.trainingPolicy?.r6?.r7;
    const branch=option && planner.state.trainingDecision && decide(entry,option,!!fork);
    if(fork && option){
      const effective=branch?.item.action??'continue';
      if((effective==='continue'?'native':effective)!==fork.detail.action)
        throw Error('R7 runtime fork mismatch');
      if(branch)fork.detail.r7=branch.item;
    }""")
    p=replace(p,'    let delivery;',"""    let r7Text;
    if(branch){
      persist(entry,'r7_decision',branch.item);
      r7Text=await propose(entry,branch,(system,data)=>fullHooks.predictR7(entry,system,data,payload.signal),
         (event,detail)=>persist(entry,event,detail));
      if(r7Text){
        const message=createUserMessage({content:[{type:'text',text:r7Text}],
          source:{kind:'kz-route-probe',form:'notice',summary:'Check the route prediction'}});
        messages.push(message);
        persist(entry,'r7_delivered',{...branch.item,messageId:message.id});
      }
    }
    let delivery;""")
    p=replace(p,'const probe=!advice &&','const probe=!advice && !r7Text &&')
    write('frozen_delta/plugin.mjs',p)
    planner=src('frozen_delta/semantic-planner.mjs')
    marker='    if(binding.route)this.evolution.receipt({...binding,callId:row.callId},row);'
    planner=replace(planner,marker,marker+"""
    if(binding.route && s.r7)receiveR7(s,{...binding,callId:row.callId},row,(k,v)=>this.event(k,v));""")
    write('frozen_delta/semantic-planner.mjs',"import {receipt as receiveR7} from './explore.mjs';\n"+planner)
    files={p.name:sha256(p.read_bytes()).hexdigest() for p in Path('frozen_delta').glob('*.mjs')}
    assert len(files)==51
    current=digest(files)
    loader=replace(src('pair-loader.mjs'),origin['source'],current)
    loader=replace(loader,'frozen?49:56','frozen?51:56')
    loader=replace(loader,'prefixOrigin:policy.r6?.origin','''prefixOrigin:policy.r6?.origin,
      firstRole:policy.r6?.r7?.at==='opening'&&policy.r6.expected!=='native'?'semantic_planner':'solver' ''')
    loader=replace(loader,'  return p.rules.every(','''  if(p.r7 && (p.r7.domain!==domain || p.review || p.rules.length ||
       !['opening','context'].includes(p.r7.at) || !Array.isArray(p.r7.rules) ||
       p.r7.rules.length>54 || !actions.includes(p.expected)))return false;
  return p.rules.every(''')
    write('pair-loader.mjs',loader)
    write('adapter.py',replace(src('adapter.py'),origin['source'],current))

    # Only the role AFTER the verified replay tape varies. Parent recording,
    # previous requests, exact state, source, workspace and all costs stay bound.
    pf=src('prefix.mjs')
    pf=replace(pf,'function forkState(log,tape,blocked)',"function forkState(log,tape,blocked,first='solver')")
    pf=replace(pf,"start.at(-1).role==='solver'","start.at(-1).role===first")
    pf=replace(pf,"check(role==='solver' && JSON.parse(init.body).model", """const first=config.firstRole??'solver';
        if(first==='semantic_planner'){
          const q=log.one('r7_decision'),d=log.one('train_decision');
          check(q.at==='opening' && ['deepen','contrast'].includes(q.action) && q.action===d.action &&
            q.route===d.route && q.revision===1 && q.anchor==='E'+log.rows('outcome').length &&
            log.rows('role_request').at(-1)?.payload?.stage==='r7_prediction','prediction_boundary');
        }else check(first==='solver','role');
        check(role===first && JSON.parse(init.body).model""")
    pf=replace(pf,'forkState(log,data.tape,denied)','forkState(log,data.tape,denied,first)')
    write('prefix.mjs',pf)

    # The previous fake relay stopped on the first post-fork call. Exercise the
    # structured proposal and one harmless native read before the terminal 403.
    mock=src('real_forks.py')
    mock=replace(mock,'            if number > len(tape):','''            if self.server.count in (1,2):
                action=job['policy']['r6']['expected']
                proposal=dict(axis='target', alternative='alternative public target' if action=='contrast' else None,
                    basis='E3',memory=None,reason='Fixture checks the public task identity only',
                    tool='read',locator='EVO_TASK.md',check='Read the public task file',
                    support='The task file contains the expected public requirement',
                    refute='The task file describes another target')
                with patch.object(fixture,'plan',lambda:proposal), patch.object(fixture,'FILES',{'EVO_TASK.md':''}):
                    frames=list(fixture.stream(5 if self.server.count==1 else 2, req))
                self.send_response(200)
                self.send_header('Content-Type','text/event-stream')
                self.end_headers()
                for frame in frames:
                    self.wfile.write(('data: '+json.dumps(frame)+'\\n\\n').encode())
                return
            if number > len(tape):''')
    mock=replace(mock,'str(exc) != "provider or time limit stop"',
                 'str(exc) not in ("provider or time limit stop","solver stopped 1")')
    mock=replace(mock,'== len(tape)+1, "wrong boundary"','== len(tape)+3, "wrong boundary"')
    write('real_forks.py',mock)
    test=src('preflight_g2.py')
    test=replace(test,"return digest(c['task'])[:16]","return digest([c['task'],c['policy']])[:20]")
    test=replace(test,"'learn61.py'","'learn61.py','run7.py','learn.py','feedback7.py','frozen_delta/explore.mjs','frozen_delta/semantic.mjs'")
    test=replace(test,"data.update(ok=True,action=t['action']", """from feedback7 import trace
        observed=trace(c,lines(next((a/'kz').glob('*.jsonl'))))
        check(observed['observed'],'offline native probe receipt missing')
        data.update(ok=True,r7=t.get('r7'),fixture=observed,action=t['action']""")
    write('preflight_g2.py',test)
    write('r7-build.json',json.dumps(dict(source=current,base=origin['source'],files=files),indent=2))
    print('BUILT',current)

if __name__=='__main__':
    build()
