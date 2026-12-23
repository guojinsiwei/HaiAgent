"""Clean retry of six unscored interrupted cases. Run Delta_v4 only. No model access during smoke."""
import fcntl,os,sys,time,traceback,importlib,subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED

assert __name__=='__main__' and __debug__
mode=sys.argv[1]
assert mode in ('rehearse','smoke','start')
if mode!='rehearse':
    assert len(sys.argv)==3
    os.environ['PAIR_SOURCE']=sys.argv[2]
else:
    assert len(sys.argv)==2 and not os.environ.get('PAIR_SOURCE')
from prepare import H,B,O,V,D,F,L,W,P,N,R,sha,digest,read,dump,base,free,cfg,files,prior,Q,pair,old_plan
lock=(H/'batch.lock').open('a')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
base()
assert not list((L/'runs').iterdir()) and free()
from environment import (engine,gate,ex,host,arms,swe,five,pin,runtime,case,save,registry,smoke,launch,app_plan)
by_group={}
GROUPS={'sweverified':'sweverified.json','tb21':'tbnew/rows.json','appworld':'appworld.json',
        'swepro':'pronew/rows.json','longcli':'longnew/rows.json'}
MODULES={'tb21':'tbnew.adapter','swepro':'pronew.adapter','longcli':'longnew.adapter'}
previous=read(V/'checked.json')['jobs']+prior['jobs']
oldids={x['row']['id'] for x in previous}
assert len(oldids)==50
oldapp={x['row']['group'] for x in previous if x['row']['benchmark']=='appworld'}
loaded={}
five.module=lambda b:loaded[b]
def verify_image(row):
    assert host.image_id(row['image_id'])==row['image_id']
    # Ensure the read-only historical Python runtime works on all target images, including minimal ones.
    p=subprocess.run(['docker','run','--rm','--pull','never','--network','none',
        '--read-only','--tmpfs','/tmp:rw,nosuid,nodev,size=100m,mode=1777',*host.isolated(),
        *host.bind(H/'python','/opt/kz-python'), *host.bind(L/'rfiles','/opt/frozen'),
        *host.bind(L/'assets/node','/opt/node'),'--entrypoint','/bin/bash',row['image_id'],'-ec',
        '/opt/node/bin/node -v; /opt/kz-python/bin/python3 -B -u /opt/frozen/recuris-dsh/worker.py < /dev/null'],
        capture_output=True,timeout=75)
    if p.returncode:raise RuntimeError(row['id']+' '+p.stderr.decode(errors='replace')[-370:])
def lock_group(b):
    dest=Q/GROUPS[b]
    rows=read(dest)
    assert len(rows)==5 and len({x['id'] for x in rows})==5
    assert all(x['benchmark']==b and x['id']==b+':'+x['task'] and x['id'] not in oldids and x['split']=='validation' for x in rows)
    if b=='appworld':
        assert len({x['group'] for x in rows})==5 and not oldapp.intersection(x['group'] for x in rows)
        app=launch.META['app_data']
        test=app_plan.members(app,'test_normal')-app_plan.members(app,'train')
        assert host.image_id(launch.META['app_image'])==app_plan.IMAGE
        for r in rows:
            assert r['task'] in test and r['group']=='appworld:'+r['task'].rsplit('_',1)[0]
            assert r['image_id']==app_plan.IMAGE and sha(app/'tasks'/r['task']/'specs.json')==r['spec']
        modules=[P(host.__file__),*(host.APP/n for n in ['world_server.py','appworld_guard.py','client.py','grade.py'])]
    elif b=='sweverified':
        import coredata
        assert P(coredata.__file__)==H/'coredata.py'
        assert rows==coredata.svrows()
        assert all(read(Q/'five/offline'/x['task']/'verified.json')['row']==x for x in rows)
        loaded[b]=coredata.swe
        modules=[P(coredata.swe.__file__),Q/'sv-materials.json',Q/'sv-checkouts.json',Q/'coredata.py',H/'coredata.py']
    else:
        loaded[b]=importlib.import_module(MODULES[b])
        assert rows==loaded[b].catalog(b),b
        modules=list(dest.parent.glob('adapter*.py'))
        folder=dest.parent
        if b=='tb21':
            modules.extend([F/'term/adapter_term.py',folder/'preflight.json',folder/'images.json'])
            record=read(folder/'preflight.json')
            assert record['model_requests']==0 and record['adapter']==sha(folder/'adapter.py')
            assert [c['row'] for c in record['rows']]==rows
            assert all(c['result']['score']==0 and c['result']['tests']['failed']>0 for c in record['rows'])
        elif b=='longcli':
            modules.extend([F/'term/adapter_term.py',F/'term/adapter_long.py',
                            folder/'source-sha256-v2.json',folder/'xv6-image.id'])
            for r in rows:
                control=folder/'smoke3'/r['task']/'verified.json'
                c=read(control)
                assert c['row']==r and c['model_calls']==0 and c['result']['score']==0
                assert c['result']['p2p']['score']==1 and c['result']['f2p']['is_pass']==0
                modules.append(control)
        elif b=='swepro':
            modules.extend([folder/'controls.json',folder/'pro-files.json'])
            controls=read(folder/'controls.json')
            assert len(controls)==len(rows)
            for c,r in zip(controls,rows):
                for k,expected in [('swe-grade',0),('gold',1)]:
                    assert c[k]['score']==expected and c[k]['tests']>0
                    assert c[k]['id']==r['task'] and c[k]['image']==r['image_id']
    imgs={r['image_id']:r for r in rows}
    for img in imgs:assert host.image_id(img)==img
    if mode!='start':
        with ThreadPoolExecutor(4) as pool:list(pool.map(verify_image,imgs.values()))
    ref=read(L/'oldplans'/(b+'.json'))['cfg']
    wall=3000 if b=='swepro' else 7200
    assert (ref['wall'],ref['max_tools'],ref['max_requests'],ref['limit_cny'],ref['effort'])==(wall,600,400,50,'low')
    proof={str(p):sha(p) for p in [dest,*modules]}
    for k,v in proof.items():
        if k==str(H/'coredata.py'):continue
        refpath=(Q/'live').resolve()/P(k).relative_to(L) if P(k).is_relative_to(L) else P(k)
        assert v==pair['files'][str(refpath)],refpath
    assert rows==[j['row'] for j in pair['jobs'] if j['label']=='delta_v5' and j['row']['benchmark']==b]
    spec=dict(rows=rows,proof=proof,wall=wall)
    jobs=[]
    for r in rows:
        assert r['id'] not in five.rows
        five.rows[r['id']]=r
        for arm in arms:
            c=case(r,arm,digest(proof))
            j=engine.make(r,'parent',c['experiment'],c['policy'])
            assert j['source']==arms[arm] and not any(j['prefix_'+k] for k in engine.EMPTY)
            jobs.append(c)
    by_group[b]=dict(spec,jobs=jobs)
    print('READY',b,[r['task'][:41] for r in rows],flush=True)
    return jobs

def common():
    assert arms=={'delta_v4':N} and cfg['workers']==cfg['per_arm']==8
    assert sha(L/'pair-check.mjs')==sha(H/'recuris-check.mjs')
    assert all(sha(L/'rfiles'/k)==v for k,v in read(H/'recuris.json').items())
    pins={str(p):sha(p) for p in [H/'environment.py',H/'prepare.py',H/'queue_v4.py',H/'recuris-loader.mjs',
                H/'recuris.json',H/'recuris-check.mjs',H/'source.json',old_plan,L/'campaign.json',W/'wire.py',F/'repair/fix_transport.py',
                D/'five/checked.json',O/'checked.json',V/'checked.json',H/'python/bin/python3']}
    for folder in ['native','delta2_evo','finish','ops','rfiles']:
        for p in (L/folder).rglob('*'):
            if p.is_file():pins[str(p)]=sha(p)
    for p in L.iterdir():
        if p.is_file() and p.suffix in ('.mjs','.py'):pins[str(p)]=sha(p)
    return pins

def check():
    pins=common()
    buckets={b:lock_group(b) for b in GROUPS}
    for b,proof in by_group.items():
        pins.update(proof['proof'])
        dest=L/'plans'/(b+'.json')
        if mode=='smoke':save(dest,proof)
        assert read(dest)==proof
        pins[str(dest)]=sha(dest)
    jobs=[buckets[b][i] for i in range(5) for b in GROUPS]
    assert len(jobs)==len(registry)==len(set(c['job'] for c in jobs))==25
    assert len(five.rows)==25 and oldids.isdisjoint(five.rows)
    assert [c['row'] for c in jobs]==[j['row'] for j in pair['jobs'] if j['label']=='delta_v5']
    assert all(j['label']=='delta_v4' and j['behavior']==N for j in jobs)
    from prepare import G,refg
    pins[str(G)]=sha(G)
    assert [j['row'] for j in jobs]==[j['row'] for j in refg['jobs']]
    assert {j['job'] for j in jobs}.isdisjoint(j['job'] for j in refg['jobs'])
    from prepare import PREV,previous,FAILED
    prev=previous()
    for p in [PREV/'checked.json',PREV/'complete.json']:
        pins[str(p)]=sha(p)
    assert [j['row'] for j in jobs]==[j['row'] for j in prev['jobs']]
    assert {j['job'] for j in jobs}.isdisjoint(j['job'] for j in prev['jobs'])
    links={j['job']:orig['job'] for j,orig in zip(jobs,prev['jobs']) if orig['job'] in FAILED}
    jobs=[j for j in jobs if j['job'] in links]
    assert len(jobs)==6 and set(links.values())==set(FAILED)
    print('RETRY ONLY',list(links.values()),flush=True)
    return dict(jobs=jobs,files=pins,groups=sorted({j['row']['benchmark'] for j in jobs}),excluded=sorted(oldids),configuration=cfg,replaces=links)

def offline(rows):
    tag='gate-'+str(time.time_ns())
    with ThreadPoolExecutor(5) as pool:
        outcomes=[pool.submit(smoke,r,arm,tag) for r in rows for arm in arms]
        return dict(tag=tag,offline=[j.result() for j in outcomes])
def schedule(plan):
    assert mode=='start' and free()
    receipt=read(L/'smoke.json')
    assert read(L/'checked.json')==plan and receipt['signature']==digest(plan)
    assert receipt['source']==N and receipt['mode']=='smoke' and len(set(receipt['offline']))==6
    jobs=plan['jobs'];pins=plan['files']
    active={};done=[];errors={};started=set()
    (H/'live').symlink_to(L)
    with (L/'launched').open('x') as stream:
        import json
        json.dump(dict(pid=os.getpid(),start=time.time(),n=6,source=N,signature=digest(plan)),stream)
    def status():
        save(L/'progress.json',dict(pid=os.getpid(),time=time.time(),api_slots=gate.SLOTS.base.count,
            active=[c['job'] for c in active.values()],done=done,errors=errors,waiting=[c['job'] for c in jobs if c['job'] not in started],
            preparing=[],held=not free()))
    def run(c):
        a=ex.run_one(c)
        if a['status']=='scored':
            d=L/'runs'/c['job']/'parent/audit'
            t=read(d/'pair-transport.json')
            assert t['tokens']>0 and all(z['requested']==z['returned']==cfg['model'] and z['endpoint']==gate.ENDPOINT for z in t['versions'])
            identity=read(d/'pair-identity.json')
            assert identity['source']==c['behavior']
            assert identity['files']==files
        return a
    status()
    with ThreadPoolExecutor(cfg['workers']) as pool:
        while True:
            for k in list(active):
                if not k.done():continue
                c=active.pop(k);j=c['job']
                try:z=k.result()
                except Exception as e:
                    (L/'logs'/(j+'.error')).write_text(traceback.format_exc())
                    z=dict(status='error',reason=type(e).__name__)
                done.append(j)
                if z['status']!='scored':
                    errors[j]=z.get('reason','unverified')
                    print('FAULT',j,errors[j],flush=True)
            if free():
                counts=Counter(t['label'] for t in active.values())
                for c in jobs:
                    if c['job'] in started or counts[c['label']]>=8:continue
                    if len(active)>=cfg['workers'] or not free():break
                    assert all(sha(P(k))==v for k,v in pins.items())
                    assert not (L/'runs'/c['job']).exists()
                    counts[c['label']]+=1
                    started.add(c['job'])
                    active[pool.submit(run,c)]=c
                    status()
                    time.sleep(0.55)
            status()
            if not active and (len(done)==6 or not free()):break
            if active:wait(active,timeout=4,return_when=FIRST_COMPLETED)
            else:time.sleep(4)
    if free() and len(done)==6:save('complete.json',read('progress.json'))

runtime(paid=mode=='start')
pin()
if mode=='rehearse':
    # Only test prepared catalogs. This run cannot authorize candidate inference.
    samples=[lock_group(b)[0]['row'] for b,dest in GROUPS.items() if (Q/dest).is_file()]
    assert samples
    print('REHEARSAL ORIGINAL BASE',offline(samples),flush=True)
else:
    plan=check()
    if mode=='smoke':
        checks=offline([j['row'] for j in plan['jobs']])
        save(L/'checked.json',plan)
        save(L/'smoke.json',dict(**checks,mode=mode,signature=digest(plan),source=N))
        print('PASSED smoke',N,'zero inference; Delta_v4 only, 6 checks',flush=True)
    else:schedule(plan)
