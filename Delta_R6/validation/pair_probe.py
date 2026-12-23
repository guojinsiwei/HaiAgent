"""Offline twin of one divergent validation fork. Keep the same scope and real commands."""
import real_forks,engine,os,tempfile,subprocess,json,shutil
from engine import ROOT,check,read,save,make,digest,host,lines,launch,NATIVE,prefix_info
from freeze_g2 import GEN,predict,filehash
TASK='swegym:bokeh__bokeh-13800'
MAIN=ROOT.parent/'delta-r6-g2-validation-20261216'
def case():
    c,=[x for x in read('plan-g2.json')['cases'] if x['task']==TASK]
    check(c['row']['split']=='validation' and c['review'] and digest(read('generation-2.json'))==GEN,'holdout')
    return c
def stage():
    check(ROOT.name=='delta-r6-g2-validation-20261216-pair' and not Path('campaign.json').exists(),'staging')
    s=Path('scout.mjs');p=Path('scout-base.mjs')
    if not p.exists():shutil.copyfile(s,p)
    check(filehash(p)=='50c6fb61aec449658910c041b7e331ee1ec1a187509aab34cf0e254b6bf85965','scout')
    shutil.copyfile('glob-view.mjs',s)
    a=Path('adapter.py')
    code=(MAIN/'adapter.py').read_text()
    tag="shutil.copyfile(ROOT/'scout.mjs',host/'scout.mjs')"
    check(code.count(tag)==1,'adapter')
    code=code.replace(tag,tag+"\n    shutil.copyfile(ROOT/'scout-base.mjs',host/'scout-base.mjs')")
    marker="let surveying=true;ctx.on('tools/execute',async(exec,next)=>{"
    check(code.count(marker)==1,'post-execute stage')
    a.write_text(code.replace(marker,"let surveying=true;ctx.on('tools/post-execute',async(exec,result,next)=>{const view=await next();if(!surveying||exec.name!=='glob'||exec.parent!==undefined||result.isError||view.kind!=='accept'||Object.hasOwn(view,'value')||!view.content)return view;return scoutReceipt(config.directory,exec,view);},{prepend:true});ctx.on('tools/execute',async(exec,next)=>{"))

from pathlib import Path
def program(a,exp):
    p=prefix_info(a)
    ctx,=json.loads(subprocess.check_output(['assets/node/bin/node','extract.mjs'],input=json.dumps([str(a/'tape.json')]).encode()))
    policy=read('generation-2.json')['policy']
    st=p['state']
    action=predict(policy,'swegym',st,ctx)
    rules=[r for r in policy['rules'] if r['domain']=='swegym' and r['state']==st]
    r6=dict(mode='validation',state=st,context=ctx,expected=action,review=True,generation=GEN,rules=rules,
        origin=dict(experiment=exp,state_sha256=p['state_sha'],prefix_sha256=p['sha']))
    return p,{**NATIVE,st:action,'r6':r6}

def mock():
    engine.setup()
    c=case();row=c['row']
    real_forks.tape=read(Path(c['path'])/'parent/audit/tape.json')['tape']
    d=Path(tempfile.mkdtemp(dir=ROOT,prefix='offline-pair-'))
    print('OFFLINE',d,flush=True)
    exp=digest([TASK,d.name]);parent=p=None;policy=NATIVE;views=[]
    class End(Exception):pass
    for arm in ['parent','child']:
        job=make(row,arm,exp,policy,p)
        out=d/arm/'audit';out.mkdir(parents=True)
        def run(spec):
            check(spec['image']==row['image_id'],'image')
            real_forks.run(job,spec,out,parent)
            raise End
        try:host.evaluate(job,out,d/arm/'scratch',run,manifest=ROOT/'all.json',**launch.META)
        except End:pass
        v=lines(out/'glob-views.jsonl')
        print('REPLAY',arm,v,flush=True)
        views.append([(x['paths'],x['sorted'],x['page']) for x in v])
        if not parent:
            parent=out;p,policy=program(out,exp)
        else:
            proof=read(out/'prefix-proof.json')
            check(proof['verified'] and proof['state_sha256']==p['state_sha'] and proof['prefix_sha256']==p['sha'],'fork')
    check(views[0] and views[0]==views[1],'unchanged paths')
    save('pair-test.json',dict(generation=GEN,folder=d.name,views=views,source=engine.SOURCE,api=0,
      verified=True,hashes={name:filehash(Path(name)) for name in ('scout.mjs','adapter.py','scout-base.mjs','pair_probe.py','pair-loader.mjs','prefix.mjs')}))
    print('VERIFIED',flush=True)
if __name__=='__main__':
    os.umask(0o077)
    import sys
    if sys.argv[1:]==['--staged']:
        mock()
    else:
        stage()
        # Reload engine only after the adapter's list of mounts is finalized.
        os.execv(sys.executable,[sys.executable,'-B','-u',__file__,'--staged'])
