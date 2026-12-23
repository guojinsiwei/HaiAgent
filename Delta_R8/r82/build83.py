"""Materialize the second stage from the separately locked first-stage source."""
from pathlib import Path
import os,hashlib
from stage import HOME
from engine import ROOT,check,digest,read
from build7 import replace
from stage82 import TARGET as PILOT
NEW=HOME/'delta-r83-20261216'
PILOT_PIN='231667627aabbc358e76ca241738a12c487306cd97fe0a4a1e8c0f8b4bcee832'
BASE='5be55d6c401befe67e75baa9c2bf9eb2d331eb1fb291739a57c2706ed41590ca'
def fingerprint(base):
    return digest({p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (base/'frozen_delta').glob('*.mjs')})
def build():
    os.umask(0o077)
    check(ROOT==Path.cwd()==NEW and not any(Path(p).exists() for p in ('campaign.json','runs','HOLD','armed83.json')),'stage')
    check(digest(read(PILOT/'campaign.json'))==PILOT_PIN and fingerprint(PILOT)==BASE,'pilot')
    def write(path,value):
        p=ROOT/path
        check(p.resolve()==p,'path')
        p.write_text(value)
    def pilot(name):return (PILOT/name).read_text()
    p=pilot('frozen_delta/probe82.mjs')
    p=replace(p,'  decision.ctx.recent_actions=recent;',"""  decision.ctx.recent_actions=recent;
  if(q.direct)return directGuide(q,decision.ctx,all);""")
    p=replace(p,'export function normalize(a,q){',"""export function normalize(a,q){
  if(q.direct) a=ground(a,q);""")
    p=replace(p,'  const bash=trial.tool===',"""  if(q.direct)return nativeNotice(q,trial,ctx,token(q));
  const bash=trial.tool===""")
    p=replace(p,'  const key=token(q);',"""  if(t.format==='direct')return apiCovered(t,row)?'covered':'insufficient';
  const key=token(q);""")
    write('frozen_delta/probe82.mjs',p+'\n'+Path('direct83.mjs').read_text())
    o=pilot('frozen_delta/online.mjs')
    o=replace(o,'protocol:82,scope:',"protocol:82,direct:config.direct===true,scope:")
    o=replace(o,"    const raw=await ask(system+prompt+",
        """    if(q.direct)system=system.replace('read|grep|bash',q.domain==='appworld'?'bash':'read|grep');
    const raw=await ask(system+prompt+""")
    o=replace(o,'if(raw && !raw.abstain && answer?.abstain)', 'if(raw && !raw.abstain && (!answer||answer.abstain))')
    write('frozen_delta/online.mjs',o)
    e=pilot('frozen_delta/explore.mjs')
    e=replace(e,'if(q.protocol===82)trial.witness=answer.witness;',"""if(q.protocol===82)trial.witness=answer.witness;
  if(q.direct)trial.format='direct';""")
    write('frozen_delta/explore.mjs',e)
    f=pilot('frozen_delta/full-integration.mjs')
    f=replace(f,"name==='semantic_planner' && payload.stage==='r7_prediction'?",
      "name==='semantic_planner' && (payload.stage==='r7_prediction'||payload.trigger?.r7?.trial?.format==='direct')?")
    write('frozen_delta/full-integration.mjs',f)
    plug=pilot('frozen_delta/plugin.mjs')
    plug="import {directInstruction} from './probe82.mjs';\n"+plug
    plug=replace(plug,"  ctx.systemPrompt.section({ name: 'kz:policy',", """  if(input.trainingPolicy?.r6?.r7?.direct && input.trainingPolicy.r6.r7.arm!=='continue')
    ctx.systemPrompt.section({name:'kz:route-observation',order:10301,text:directInstruction,interpolate:false});
  ctx.systemPrompt.section({ name: 'kz:policy',""")
    write('frozen_delta/plugin.mjs',plug)
    current=fingerprint(ROOT)
    for name in ['adapter.py','pair-loader.mjs']:
        write(name,replace(pilot(name),BASE,current))
    print('R83',current)
if __name__=='__main__':build()
