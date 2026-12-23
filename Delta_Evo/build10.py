"""Build two independent, pinned plugin trees. Only the candidate imports the workflow."""
import hashlib, json, os, shutil
from pathlib import Path

HERE=Path(__file__).resolve().parent
R9=HERE.parent/'delta-r9-20261216'
NATIVE='5e342ae55aae10e97072474955bff3b8477b6f23769db232f3a8515978853bb6'
PRIOR='ec9078143a5693b7410ca1dc1662c615e17c09edd073d32a75acd27bd0d33c8f'
def fp(d):
    sums={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in d.glob('*.mjs')}
    return hashlib.sha256(json.dumps(sums,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def edit(v,a,b):
    if v.count(a)!=1:raise RuntimeError('source drift '+a[:90])
    return v.replace(a,b)
def read(name):return (R9/name).read_text()
def write(name,text):
    a=HERE/name
    if a.resolve()!=a:raise RuntimeError('write target')
    a.write_text(text)

def build():
    assert HERE==Path.cwd() and HERE.name=='delta-evo-r10-20261217' and fp(HERE/'native')==NATIVE
    assert fp(R9/'frozen_delta')==PRIOR and not any((HERE/f).exists() for f in ('campaign.json','runs','HOLD'))
    os.umask(0o077)
    m=(HERE/'native/full-integration.mjs').read_text()
    m="import {executeWorkflow} from './workflow10.mjs';\n"+m
    m=edit(m,'    if(!planner.due(clock))return;',"""    if(!signal?.aborted && input.trainingPolicy?.workflow &&
        (process.env.KZ_APPWORLD!=='1'||!(await worldControl())?.submitted) &&
        await executeWorkflow(e,input.trainingPolicy.workflow,clock,requests,
          (system,data)=>role(e,'semantic_planner',system,data,signal),
          (name,detail)=>record(e,name,detail)))return;
    if(!planner.due(clock))return;""")
    write('frozen_delta/full-integration.mjs',m)
    shutil.copyfile('workflow10.mjs','frozen_delta/workflow10.mjs')
    current=fp(HERE/'frozen_delta')
    a=edit(read('adapter.py'),PRIOR,current)
    a=edit(a,"source = ROOT/'frozen_delta' if frozen else EVO/'src'",
        "source = ROOT/('native' if job['source']=='"+NATIVE+"' else 'frozen_delta')")
    # All R10 arms solve entire tasks. No fixture history or R9 release hook in the transport.
    a=a[:a.index("    shutil.copyfile(ROOT/'prefix.mjs'")]+a[a.index("    (host/'transport.mjs')"):]
    write('adapter.py',a)
    q=read('pair-loader.mjs')
    q=edit(q,"const expected=frozen?'"+PRIOR+"'","const native=job.policy?.workflow===null;\n  const expected=native?'"+NATIVE+"':frozen?'"+current+"'")
    q=edit(q,'frozen?55:56','native?44:45')
    q=q[:q.index('function validPolicy(')]+"""function validPolicy(policy,arm,domain,split){
  const w=policy.workflow;
  return arm==='parent' && ['train','validation'].includes(split) && Object.keys(policy).join(',')==='workflow' &&
    (w===null || (Object.keys(w).join(',')==='rules' && Array.isArray(w.rules) && w.rules.length>0 && w.rules.length<=3));
}
"""
    write('pair-loader.mjs',q)
    a=edit(read('engine.py'),'experiment=exp,source=SOURCE,',
      "experiment=exp,source=('"+NATIVE+"' if policy.get('workflow',False) is None else SOURCE),")
    write('engine.py',a)
    a=read('budget81.py')
    a=a[:a.index("    p=read(a/'prefix-proof.json')")]+"    check(job['arm']=='parent' and not job['prefix_requests'],'fresh')\n"+a[a.index("    pin=read(a/'pair-identity.json')"):]
    a=edit(a,"pin['source']==SOURCE","pin['source']==job['source']")
    a=edit(a,"job['arm'],SOURCE]","job['arm'],job['source']]")
    write('budget81.py',a)
    print('Built',NATIVE,current)
if __name__=='__main__':build()
