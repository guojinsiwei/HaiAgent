"""Build in a new sibling of the original frozen runtime, never patch an old run."""
from pathlib import Path
from hashlib import sha256
import json, subprocess, os
from plan_contract import patch_contract
from repair_gate import patch_gate
from delta2_evo.datasets.build import digest

ROOT=Path(__file__).resolve().parent
BASE=ROOT.parent/'delta-r6-g2-validation-20261216'
SOURCE='5fb7e6c7a743633dd3dc3b17da47ef4ff65af59df4a7a7d0e67d26fe5b521924'
CAMPAIGN='814dd26a13518998f59048af59b31706a25f9cdd80479fc3fe27dc72334a060d'
G2='46d544bdc5d67bd8c00a5cfba8887b0821c6f5e6295f2606e15f233863b6d0fa'


def replace(text, old, new):
    if text.count(old)!=1:
        raise ValueError('source mismatch '+old[:100])
    return text.replace(old,new)


def build():
    if not (ROOT==Path.cwd() and ROOT.name in ('delta-r61-20261216','delta-r611-20261216') and
            not any((ROOT/f).exists() for f in ('campaign.json','runs','HOLD'))):
        raise ValueError('not a fresh R6.1 root')
    if digest(json.loads((BASE/'campaign.json').read_bytes()))!=CAMPAIGN:
        raise ValueError('unexpected base')
    files={f.name:f.read_bytes().decode() for f in (BASE/'frozen_delta').glob('*.mjs')}
    def ident():
        return digest({k:sha256(v.encode()).hexdigest() for k,v in files.items()})
    if len(files)!=49 or ident()!=SOURCE:
        raise ValueError('wrong parent')
    for name in ('decision.mjs','plugin.mjs','full-integration.mjs','semantic-planner.mjs'):
        files[name]=files[name].replace('\r\n','\n')
    js, plugin='decision.mjs','plugin.mjs'
    d=files[js].split('// Called after the native tick.')[0]
    if 'function r6Stall' in d:
        raise ValueError('unexpected review hook')
    files[js]=replace(d,'review:program?.review===true,',
        'review:program?.review===true,reviewKinds:program?.reviewKinds,reviewPolicy:program?.reviewPolicy,')+(ROOT/'closure.mjs').read_text()
    files['full-integration.mjs']=patch_contract(files['full-integration.mjs'])
    files[plugin]=replace(files[plugin],'import {firstDecision}', 'import {firstDecision,reviewAdvice}')
    files[plugin]=replace(files[plugin],'    const probe=planner.evolution?.probe({',"""    let delivery;
    const advice=reviewAdvice(entry,(event,detail)=>{delivery={event,detail};});
    if(advice){
      const msg=createUserMessage({content:[{type:'text',text:advice}],
        source:{kind:'kz-route-probe',form:'notice',summary:'Reviewed next observation'}});
      messages.push(msg);
      persist(entry,delivery.event,{...delivery.detail,messageId:msg.id});
    }
    const probe=!advice && planner.evolution?.probe({""")
    p='semantic-planner.mjs'
    files[p]="import {trackReceipt} from './decision.mjs';\nimport {project} from './route-observation.mjs';\n"+files[p]
    hook='    if(binding.route)this.evolution.receipt({...binding,callId:row.callId},row);'
    files[p]=replace(files[p],hook,hook+"""
    if(binding.route && s.r6Review?.delivered)
      trackReceipt(s,{...binding,callId:row.callId},project(row,binding.reconnaissance),row,(k,v)=>this.event(k,v));""")
    current=ident()
    def write(path,text):
        target=ROOT/path
        if target.resolve()!=target or target.stat().st_nlink!=1:
            raise ValueError('shared mutable path')
        target.write_text(text)
        if target.suffix=='.mjs':
            subprocess.run(['assets/node/bin/node','--check',str(target)],check=True)
    for name,text in files.items():
        if text!=(ROOT/'frozen_delta'/name).read_bytes().decode():
            write('frozen_delta/'+name,text)
    loader=replace((BASE/'pair-loader.mjs').read_text(),SOURCE,current)
    loader=replace(loader,"split!=='validation'||!p||","!['train','validation'].includes(split)||!p||")
    loader=replace(loader,"p.mode!=='validation'||", """p.mode!==split||!/^[a-f0-9]{64}$/.test(p.reviewPolicy)||
      !Array.isArray(p.reviewKinds)||!p.reviewKinds.every(x=>['cycle','interleaved','revisit'].includes(x))||
      p.review!==(p.reviewKinds.length>0)||""")
    write('pair-loader.mjs',loader)
    write('adapter.py',replace((BASE/'adapter.py').read_text(),SOURCE,current))
    gate='delta2_evo/deployment/gate.py'
    write(gate,patch_gate((BASE/gate).read_text()))
    for name in ['preflight_g2.py','launch_g2.py']:
        body=(BASE/name).read_text()
        body=replace(body,"t['mode']=='validation' and t['generation']==GEN" if name.startswith('preflight') else
            "t['mode']=='validation'", "t['mode']==c['row']['split'] and t['reviewPolicy']==c['policy']['r6']['reviewPolicy'] and t['reviewKinds']==c['policy']['r6']['reviewKinds']"+
            (" and t['generation']==GEN" if name.startswith('preflight') else ""))
        if name.startswith('preflight'):
            body=replace(body,"'frozen_delta/full-integration.mjs'","'frozen_delta/full-integration.mjs','frozen_delta/plugin.mjs','frozen_delta/semantic-planner.mjs','run61.py','learn61.py'")
        else:
            # Block accidental calls to the original scheduler in this tree.
            body=body.split('def run(mode):')[0]
        write(name,body)
    print('R6.1',current)


if __name__=='__main__':
    os.umask(0o077)
    build()
