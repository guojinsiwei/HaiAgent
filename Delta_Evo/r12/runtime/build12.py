"""Build the frozen R12 plugin from the signed Delta tree and the R11 execution path."""
import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DELTA = HERE.parents[1]
NATIVE = '5e342ae55aae10e97072474955bff3b8477b6f23769db232f3a8515978853bb6'
R11 = '36caad6b0176451245429cee2ddf433794aa3083f7cc2c9c7cc233972d7c3bc6'

def sha(data):
    return hashlib.sha256(data).hexdigest()

def encode(data):
    return json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False)

def sums(tree):
    return {f.name:sha(f.read_bytes()) for f in sorted(tree.glob('*.mjs'))}

def check(ok, message):
    if not ok:
        raise ValueError(message)

def unique(items):
    result = dict(items)
    check(len(result)==len(items), 'duplicate model field')
    return result

def replace(text, needle, value):
    check(text.count(needle)==1, 'unexpected source near '+needle[:50])
    return text.replace(needle, value)

def install_r11(native, tree, workflow):
    files = sums(native)
    check(len(files)==44 and sha(encode(files).encode())==NATIVE, 'wrong Delta source')
    tree.mkdir()
    for name in files:
        shutil.copyfile(native/name, tree/name)
    hook = tree/'full-integration.mjs'
    text = "import {executeWorkflow} from './workflow10.mjs';\n"+hook.read_text(encoding='utf-8')
    due = '    if(!planner.due(clock))return;'
    text = replace(text, due, """    if(!signal?.aborted && input.trainingPolicy?.workflow &&
        (process.env.KZ_APPWORLD!=='1'||!(await worldControl())?.submitted) &&
        await executeWorkflow(e,input.trainingPolicy.workflow,clock,requests,
          (system,data)=>role(e,'semantic_planner',system,data,signal),
          (name,detail)=>record(e,name,detail)))return;
"""+due)
    hook.write_bytes(text.encode())
    (tree/'workflow10.mjs').write_bytes(workflow.read_text(encoding='utf-8').encode())
    check(sha(encode(sums(tree)).encode())==R11, 'R11 source drift')

def install_runtime(tree):
    # The first Solver step follows the initial plan in the same beforeStep().
    # Evaluate its opening *after* the native plan commits, outside the catch
    # for native protocol errors. Waiting for the next turn misses that point.
    hook=tree/'full-integration.mjs'
    content=hook.read_text(encoding='utf-8')
    content=replace(content,'    if(!signal?.aborted && input.trainingPolicy?.workflow &&',
                    '    const applyTransfer=async()=>!signal?.aborted && input.trainingPolicy?.workflow &&')
    content=replace(content,'(name,detail)=>record(e,name,detail)))return;',
                    '(name,detail)=>record(e,name,detail));\n    if(await applyTransfer())return;')
    content=replace(content,"planner.unavailable(error.message,clock);record(e,'semantic_plan_failed',{error:error.message});\n    }",
                    """planner.unavailable(error.message,clock);record(e,'semantic_plan_failed',{error:error.message});
      return;
    }
    if(planner.state.revision===1)await applyTransfer();""")
    hook.write_bytes(content.encode())
    wf=tree/'workflow10.mjs'
    text=wf.read_text(encoding='utf-8')
    text="""import {select, modelId} from './selector12.mjs';
import {describe} from './features.mjs';
"""+text
    text=replace(text,'if(!policy?.rules?.length)return false;',"""if(!policy)return false;
  require10(policy.rules?.length===1&&policy.rules[0]?.model_sha256===modelId,'r12_model_mismatch');""")
    text=replace(text,'  const rows=Object.values(s.evidence).filter(r=>r.semanticRoute===z.active&&r.executed&&!r.jobStage&&',
                 """  const opening=z.revision===1&&z.switches===0&&z.totalVisited===0&&old.executions===0&&
    z.history[0]?.trigger?.kind==='initial'&&z.history[0].from===null&&z.history[0].to===z.active;
  const phase=opening?'opening':'route';
  const rows=Object.values(s.evidence).filter(r=>(opening?!r.semanticRoute:r.semanticRoute===z.active)&&
    r.executed===true&&!r.jobStage&&""")
    text=replace(text,"!r.callId?.startsWith('kz-rollback-'));",
                 """!r.callId?.startsWith('kz-rollback-'))
    .sort((a,b)=>Number(a.id.slice(1))-Number(b.id.slice(1))).slice(-7);""")
    text=replace(text,'clock-(z.lastAttemptClock??-100)<p.config.semanticPlannerCooldown)return false;',
                 """(opening?(mem.openingAnchor||urgent):
       clock-(z.lastAttemptClock??-100)<p.config.semanticPlannerCooldown))return false;
  if(opening)mem.openingAnchor=last.id;
  // Only reviews have action labels. Never intervene on ordinary tool receipts.
  if(!opening&&(!z.pending||!p.due(clock)))return false;""")
    text=replace(text,'  const rule=policy.rules.find(r=>r.when.every(f=>flags.has(f)));',"""  const description=describe({goal:s.taskGoal,route:old,rows,
    rival:flags.has('rival'),memory:flags.has('memory')});
  const match=select(description.features,phase);
  const blocked=urgent;
  const budget=match.steps&&s.usage.requests+match.steps.length+2>=limit;
  const transfer={model:modelId,phase,cluster:match.id,score:match.score,minimum:match.minimum,
    reason:blocked?'mandatory_native_replan':budget?'budget':match.reason};
  emit('transfer_decision',{...transfer,anchor:last.id,from:z.active,steps:match.steps??[]});
  if(!match.steps||blocked)return false;
  const rule=match;""")
    text=replace(text,'const info={signals:', 'const info={transfer,signals:')
    # A probe preserves the active route and does not manufacture a planner revision.
    text=replace(text,"      if(op==='switch')", """      if(op==='deepen'){
        const length=Number(rule.steps.find(x=>x.startsWith('execute_')).slice(-1));
        const test=ctx.challenge?{premise:ctx.challenge.premise,test:ctx.challenge.test}:
          {subgoal:ctx.decompose.subgoal,acceptance:ctx.decompose.acceptance};
        if(ctx.challenge&&ctx.decompose)test.focus=ctx.decompose.subgoal;
        const w=mem.window={length,start:old.executions,route:z.active,revision:z.revision,count:0,
          test,reassess:rule.steps.includes('reassess')};
        emit('evo_committed',{...info,to:z.active,revision:z.revision,length,prefer:'current',selected:'current'});
        hint(full,w,length);
        return true;
      }
      if(op==='switch')""")
    text=replace(text,'JSON.stringify({target:plan.target', 'JSON.stringify({distinguishing_test:window.test,target:plan.target')
    text=replace(text,'progress:plan.progress_signal,distinguishing_test:window.test','progress:plan.progress_signal')
    wf.write_bytes(text.encode())

def build(model, native, workflow, features, out, node='node'):
    check(not out.exists() and not out.is_symlink(), 'new output directory required')
    raw=model.read_bytes()
    m=json.loads(raw,object_pairs_hook=unique)
    # Only model parameters travel with the plugin. No task, trajectory, or reward text.
    frozen={k:m[k] for k in ('weights','min_similarity')}
    frozen['clusters']=[{k:c[k] for k in ('id','phase','center','steps','min_similarity') if k in c}
                        for c in m['clusters']]
    model_id=sha(raw)
    policy={'workflow':{'rules':[{'model_sha256':model_id}]}}
    out.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        dest=Path(tmp)/'bundle'
        tree=dest/'frozen_delta'
        dest.mkdir()
        install_r11(native,tree,workflow)
        install_runtime(tree)
        shutil.copyfile(features,tree/'features.mjs')
        src=(HERE/'selector12.mjs').read_text(encoding='utf-8')
        src+="\nimport {FEATURE_NAMES} from './features.mjs';\n"
        src+="export const modelId='"+model_id+"';\n"
        src+="export const select=buildSelector("+encode(frozen)+",FEATURE_NAMES);\n"
        (tree/'selector12.mjs').write_bytes(src.encode())
        subprocess.run([node,'--check','full-integration.mjs'],cwd=tree,check=True,timeout=15)
        subprocess.run([node,'--input-type=module','-e',"import './workflow10.mjs'"],cwd=tree,
                       check=True,timeout=15)
        hashes=sums(tree)
        manifest=dict(baseline=NATIVE,parent=R11,source=sha(encode(hashes).encode()),files=hashes,
                      model_sha256=model_id,policy_sha256=sha(encode(policy).encode()),
                      clusters=len(frozen['clusters']),build_sha256=sha(Path(__file__).read_bytes()))
        for name,obj in [('release.json',manifest),('policy.json',policy)]:
            (dest/name).write_bytes(encode(obj).encode())
        dest.rename(out)
    return manifest

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--model',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--native',type=Path,default=DELTA/'.test-base')
    p.add_argument('--features',type=Path,default=HERE.parent/'features.mjs')
    p.add_argument('--workflow',type=Path,default=DELTA/'workflow10.mjs')
    p.add_argument('--node',default='node')
    release=build(**vars(p.parse_args()))
    print('R12',release['source'],release['model_sha256'],release['clusters'])
