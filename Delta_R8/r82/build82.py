"""Materialize a fresh implementation on the preserved R8.1 source; patch only the experiment path."""
from pathlib import Path
from hashlib import sha256
import json,os
from stage import HOME
from delta2_evo.datasets.build import digest
from build7 import replace
from stage82 import OLD,TARGET
F='frozen_delta/'
def source(name):
    return (OLD/name).read_text()
def write(name,text):
    check=(TARGET/name).resolve()
    if check!=TARGET/name:raise ValueError(name)
    check.write_text(text)
def build():
    os.umask(0o077)
    assert Path.cwd()==TARGET and not any(Path(p).exists() for p in ('campaign.json','runs','HOLD'))
    for name in ['probe82.mjs','window82.mjs']:
        write(F+name,Path(name).read_text())
    online=source(F+'online.mjs')
    online="import {prepare,normalize,notice,receive} from './probe82.mjs';\n"+online
    online=replace(online,"const choice=choose(config,ctx.features);","""const choice=choose(config,ctx.features);
  if(config.arm==='learned' && choice.action==='continue')
    return defer(planner,'no_applicable_rule');""")
    online=replace(online,'s.r7={...item,scope:state.scope,',
            "s.r7={...item,domain:config.domain,rewrite:config.rewrite??[],protocol:82,scope:state.scope,")
    online=replace(online,'const message=await predict(entry,decision,(system,data)=>ask(system+prompt,data),emit);',
        """const how=prepare(q,entry,decision);
  const message=await predict(entry,decision,async(system,data)=>{
    const raw=await ask(system+prompt+' '+how,data);
    const answer=normalize(raw,q);
    if(raw && !raw.abstain && answer?.abstain){
      emit('r82_rejected',{anchor:q.anchor,reason:'invalid_target_or_witness'});
      return null;
    }
    return answer;
  },emit);""")
    online=replace(online,'  return message;','  return notice(q,q.trial,decision.ctx);')
    online=online[:online.index("  observe(s,binding")]+"""  if(q.protocol!==82)return observe(s,binding,row,emit);
  receive(s,binding,row,emit);
}

"""+online[online.index('export function reconsider'):]
    write(F+'online.mjs',online)
    explore=replace(source(F+'explore.mjs'),'  q.trial=trial;',
        '  if(q.protocol===82)trial.witness=answer.witness;\n  q.trial=trial;')
    explore=replace(explore,'"tool":"read|grep|glob|bash"', '"tool":"read|grep|bash","witness":"specific identifier whose value or definition will be visible"')
    write(F+'explore.mjs',explore)
    full=source(F+'full-integration.mjs')
    full="import {focusReview} from './window82.mjs';\n"+full
    full=replace(full,'  async function role(entry,name,system,payload,signal) {',"""  async function role(entry,name,system,payload,signal) {
    if(name==='semantic_planner')payload=focusReview(payload,entry.full.state.evidence);
    const roleRules=name==='semantic_planner' && payload.stage==='r7_prediction'?
      APPWORLD_REVIEW_RULES.replace(/Use the exact direct command: python [^\\n]+/,
        'For read-only inspection pass Python on stdin to python /opt/experiment/client.py --read-only. Use a public API or documentation symbol as the target. Never expose credentials.'):APPWORLD_REVIEW_RULES;""")
    full=replace(full,"+'\\n'+APPWORLD_REVIEW_RULES" if "+'\\n'+APPWORLD_REVIEW_RULES" in full else "'\\n'+APPWORLD_REVIEW_RULES",
           "+'\\n'+roleRules" if "+'\\n'+APPWORLD_REVIEW_RULES" in full else "'\\n'+roleRules")
    assert 'exact direct command: python' in source(F+'appworld-review.mjs')
    write(F+'full-integration.mjs',full)
    # This tag is present only in a solver prompt. Store the correlation, never prompt contents.
    adapter=source('adapter.py')
    anchor="    (infra/'pair-responses.mjs').write_bytes(responses.encode())"
    inject="""    signal="      event('request', { lease, attempt, retryOf,"
    if responses.count(signal)!=1:raise ValueError('wire drift')
    responses=responses.replace(signal,'''      if(ctx.role==='solver') {
        const probeIds=[...new Set(body.match(/route-check-[a-f0-9]{12}/g)??[])];
        if(probeIds.length)record('wire82',{lease,logical_request:ctx.number,probeIds});
      }
'''+signal)
"""
    adapter=replace(adapter,anchor,inject+anchor)
    prior='19c43bb03f83c2ce9cb2df29c43e918ff9f7466d2271125ea8b5a6106513ec32'
    def fingerprint(path):return digest({p.name:sha256(p.read_bytes()).hexdigest() for p in (path/F).glob('*.mjs')})
    assert fingerprint(OLD)==prior and len(list(Path(F).glob('*.mjs')))==54
    current=fingerprint(TARGET)
    write('adapter.py',replace(adapter,prior,current))
    write('pair-loader.mjs',replace(replace(source('pair-loader.mjs'),prior,current),'frozen?52:56','frozen?54:56'))
    # Every enlarged observation is independently rechecked in audit_new() via Node.
    audit=source('trace8.py')
    audit=replace(audit,"ev['tool']==o['tool']==trial['tool'] and matches(ev,trial['locator']) and",
             """((ev['tool']==o['tool']==trial['tool'] and matches(ev,trial['locator']))
             if 'rewrite' not in config else (
          ev['tool']==o['tool'] and (ev['tool']==trial['tool'] or
              (trial['tool']=='grep' and ev['tool']=='read')) and
          not ev.get('failureObserved') and ev.get('exitCode') in (0,None) and
          o.get('match') in ('covered','labelled') and trial.get('witness'))) and""")
    write('trace8.py',audit)
    # Legacy test entry imports repository siblings absent in this isolated copy.
    write('online.mjs',source('online.mjs').replace('../Delta_R7/','./frozen_delta/'))
    test=replace(source('deployed.test.mjs'),"locator:'parser.py',check:","locator:'parser.py',witness:'str',check:")
    test=replace(test,'assert.match(msg,/Continue ordinary work/);',
                 r"assert.match(msg,/route-check-[a-f0-9]{12}/);assert.match(msg,/exposes str/);")
    test=replace(test,'for(let i=0;i<3;i++){','for(let i=0;i<5;i++){')
    write('deployed.test.mjs',test)
    print('R82',current)
if __name__=='__main__':build()
