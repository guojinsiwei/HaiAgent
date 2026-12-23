from deep import *
import bench25,gateway,types,shutil,traceback,fcntl,tempfile,concurrent.futures as cf
from collections import Counter
ARMS=('ead','delta_v4')
def digest(p):return sha(p.read_bytes())
def lines(p):return [json.loads(z)for z in p.read_bytes().splitlines()if z]if p.exists()else[]
def setup(cfg):
    global rows,evaluate,host,launch,experiment,plan
    rows,evaluate,host,launch=bench25.prepare_bench()
    v=launch.ROOT
    # The original reviewer resolves its Node runtime relative to this path.
    os.chdir(v)
    files={p.name:digest(p)for p in (v/'native').glob('*.mjs')}
    assert len(files)==45 and sha(serial(files))==bench25.V4
    assert digest(v/'assets/kz/node_modules/@deepseek-ai/dsh/package.json')=='0a85203e3e907dd2e3bec34324a2494758ca6cdee234b07090a7c8df0b11acac'
    assert not held()
    (H/'support').mkdir(exist_ok=True)
    client=v/'delta2_evo/src/review-client.mjs'
    shutil.copyfile(client,H/'support/review-client.mjs')
    patch=(v/'delta2_evo/deployment/route.yml').read_text().replace('relaycore-gpt','relaycore-deepseek').replace('gpt-6.2-sol',cfg['model'])
    (H/'route.yml').write_text(patch)
    assert cfg['model'] in patch
    plan=dict(cfg=cfg,rows=rows,arms=ARMS,workers=8,limit=16,profile=gateway.profile(cfg),v4=bench25.V4,
        source=files,assets=str(v),route=route.HOST,dsh='0.2.0-rc.2',temperature=[curve(i)for i in range(11)],other=.3,
        files={str(p):digest(p)for p in [*[H/k for k in ('worker.mjs','gateway.py','deep.py','runner.py','bench25.py','route.yml','support/review-client.mjs')],
          C/'wire.py',C/'route.py',v/'assets/kz/config/common.patch.yml',v/'delta2_evo/deployment/launch.py',v/'delta2_evo/deployment/reviewer.py']})
    experiment=sha(serial(plan))
def make(row,arm,phase):
    jid=sha(serial([experiment,arm,row['id'],phase]))
    return dict(id=jid,experiment=experiment,task=row['id'],arm=arm,cfg=plan['cfg'],phase=phase,workspace=row['workdir'],
        benchmark=row['benchmark'],source=bench25.V4 if arm=='delta_v4' else None,group=row['group'],split=row['split'],
        wall=3000 if row['benchmark']=='swepro' else 7200,prefix_seconds=0,prefix_requests=0,prefix_spent=0,prefix_tokens=0)
def invoke(job,audit,spec):
    assert spec['image']==next(x['image_id']for x in rows if x['id']==job['task'])
    offline=job['phase']=='smoke'
    mounts={'src':launch.ROOT/'native','host':H/'support','deployment/worker.mjs':H/'worker.mjs','deployment/route.yml':H/'route.yml'}
    overrides={'/opt/delta2_evo/'+k:v for k,v in mounts.items()}
    def bind(src,dst,read_only=True):
        return host.bind(overrides.get(dst,src),dst,read_only)
    original=launch.solve
    run=types.FunctionType(original.__code__,dict(original.__globals__,bind=bind,gate=gateway.gate),original.__name__,original.__defaults__)
    run.__kwdefaults__=original.__kwdefaults__
    run(job=job,spec=spec,directory=audit,evo_policy=None,offline=offline)
    identity=read(audit/'identity.json')
    assert identity['experiment']==experiment and identity['arm']==job['arm'] and identity.get('source')==job['source'] and identity['dsh']==plan['dsh']
    assert identity['profile']==plan['profile'] and identity['worker']==plan['files'][str(H/'worker.mjs')]
    assert (audit/'dsh.jsonl').stat().st_size>0
    return True
def probe(root,row,arm,phase):
    job=make(row,arm,phase)
    out=root/(row['benchmark']+'-'+arm); audit=out/'audit';work=out/'work'
    audit.mkdir(parents=True);work.mkdir()
    save(out/'job.json',job)
    (work/'EVO_TASK.md').write_text('This is a sandbox test. Use the bash tool to run pwd in this workspace. Once you have checked the working directory, reply OK. Do not change files.')
    host.invoke(lambda spec:invoke(job,audit,spec),job,row['image_id'],['--network','none',*host.bind(work,row['workdir'],False)],row['workdir'])
    meter=read(out/'meter.json')
    led=lines(audit/'host-ledger.jsonl')
    print('probe',out.name,meter,[(l['role'],l['temperature'],l.get('calls'))for l in led],flush=True)
    events=lines(audit/'dsh.jsonl')
    assert events[-1]['type']=='final' and any(x['type']=='tool_result'and x.get('status')!='error' and row['workdir']in str(x.get('result'))for x in events),out
    if arm=='ead':assert meter['solver']>=2 and (audit/'tools.jsonl').exists() and all(not k.startswith('kz_')for k in led[0]['tools'])
    else:assert any(k.startswith('kz_') for k in led[0]['tools'])
    if phase=='canary':
        assert meter['physical']>0 and any(l.get('calls')and'bash'in l['calls']for l in led)
    return meter
def checks(mode):
    target=H/(mode+'-'+uuid.uuid4().hex[:8])
    print('checking',target,experiment,flush=True)
    group={}
    for row in rows:group.setdefault(row['benchmark'],row)
    wanted=list(group.values())if mode=='smoke'else[group['tb21']]
    with cf.ThreadPoolExecutor(4) as pool:
        futures=[pool.submit(probe,target,r,a,mode)for r in wanted for a in ARMS]
        results=[f.result()for f in futures]
    save(H/(mode+'.json'),dict(root=str(target),experiment=experiment,mode=mode,passed=len(results),time=now()))
    print('PASSED',mode,len(results),flush=True)
def main():
    mode=sys.argv[1]
    with (H/'dispatch.lock').open('a')as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        cfg=dict(group='normal',model='deepseek-v4.1-flash-1214',account_reasoning=True)
        setup(cfg)
        if mode=='smoke':return checks(mode)
        assert read(H/'smoke.json')['experiment']==experiment
        if mode=='canary':return checks(mode)
        assert read(H/'canary.json')['experiment']==experiment and mode=='start'
        from dispatch25 import dispatch
        dispatch(H,plan,experiment,rows,make,invoke,evaluate)
if __name__=='__main__':main()

