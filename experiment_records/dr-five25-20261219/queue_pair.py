"""Start two eight-worker lanes; seal inputs separately as each grader passes."""
import fcntl, os, json, sys, time, traceback, importlib, threading, subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
from environment import (H,L,B,O,F,W,V,P,sha,digest,read,dump,cfg,engine,gate,ex,host,arms,
                         swe,svrows,awrows,five,free,pin,runtime,case,save,registry)
GROUPS={'sweverified':'sweverified.json','tb21':'tbnew/rows.json','appworld':'appworld.json',
        'swepro':'pronew/rows.json','longcli':'longnew/rows.json'}
MODULES={'tb21':'tbnew.adapter','swepro':'pronew.adapter','longcli':'longnew.adapter'}
previous=read(V/'checked.json')['jobs']
oldids={x['row']['id'] for x in previous}
assert len(oldids)==25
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
    dest=H/GROUPS[b]
    rows=read(dest)
    assert len(rows)==5 and len({x['id'] for x in rows})==5
    assert all(x['benchmark']==b and x['id']==b+':'+x['task'] and x['id'] not in oldids and x['split']=='validation' for x in rows)
    if b=='appworld':
        assert len({x['group'] for x in rows})==5 and not oldapp.intersection(x['group'] for x in rows)
        assert rows==awrows()
        modules=[P(host.__file__),*(host.APP/n for n in ['world_server.py','appworld_guard.py','client.py','grade.py'])]
    elif b=='sweverified':
        assert svrows()==rows and all(read(L/'offline'/x['task']/'verified.json')['row']==x for x in rows)
        loaded[b]=swe
        modules=[P(swe.__file__)]
    else:
        loaded[b]=importlib.import_module(MODULES[b])
        assert rows==loaded[b].catalog(b),b
        modules=list(dest.parent.glob('adapter*.py'))
        if b=='tb21':modules.append(F/'term/adapter_term.py')
        if b=='longcli':modules.extend([F/'term/adapter_term.py',F/'term/adapter_long.py'])
    imgs={r['image_id']:r for r in rows}
    with ThreadPoolExecutor(4) as pool:list(pool.map(verify_image,imgs.values()))
    ref=read(L/'oldplans'/(b+'.json'))['cfg']
    wall=3000 if b=='swepro' else 7200
    assert (ref['wall'],ref['max_tools'],ref['max_requests'],ref['limit_cny'],ref['effort'])==(wall,600,400,50,'low')
    proof={str(p):sha(p) for p in [dest,*modules]}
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
    dump(L/'plans'/(b+'.json'),dict(spec,jobs=jobs))
    print('READY',b,[r['task'][:41] for r in rows],flush=True)
    return jobs
def verify_common():
    assert sha(L/'pair-check.mjs')==sha(H/'recuris-check.mjs') and sha(L/'native-loader.mjs')==sha(O/'native-loader.mjs')
    assert sha(L/'native-check.mjs')==sha(O/'native-check.mjs')
    assert all(sha(L/'rfiles'/k)==v for k,v in read(H/'recuris.json').items())
    pinned=read(O/'checked.json')['files']
    for k,v in pinned.items():
        p=P(k)
        if p.is_relative_to(O) and (L/p.relative_to(O)).is_file() and p.name not in ('pair-check.mjs','campaign.json'):
            assert sha(L/p.relative_to(O))==v,k
    # A local, non-billing Docker gate run has to reach the intended role for each arm.
    found=set()
    for f in (L/'offline').glob('gate-*/*/pair-identity.json'):
        d=f.parent
        ident=read(f)
        if not (d/'host-ledger.jsonl').exists():continue
        if ident['source']==arms['recuris'] and ident['loader']!=sha(H/'recuris-loader.mjs'):continue
        calls=engine.lines(d/'host-ledger.jsonl')
        if any(x['event']=='reserved' for x in calls) and not any(x['event']=='headers' for x in calls):
            found.add(ident['source'])
    assert found==set(arms.values())
    return {str(f):sha(f) for f in [H/'environment.py',H/'coredata.py',H/'prepare.py',H/'queue_pair.py',H/'recuris-loader.mjs',
                       H/'recuris-check.mjs',L/'campaign.json',L/'pair-check.mjs',W/'wire.py',F/'repair/fix_transport.py',
                       L/'native-loader.mjs',L/'native-check.mjs',L/'adapter.py',L/'engine.py',H/'python/bin/python3']}
def schedule(mode):
    assert not (L/'launched').exists() and free() and not list((L/'runs').iterdir())
    runtime()
    pin()
    pins=verify_common()
    plans={}
    errors={}
    active={}
    done=[]
    started=set()
    def refresh():
        for b,rel in GROUPS.items():
            if b in plans or not (H/rel).is_file():continue
            jobs=lock_group(b)
            assert len(jobs)==10 and not {j['job'] for j in jobs}.intersection(j['job'] for rows in plans.values() for j in rows)
            plans[b]=jobs
        ordered=[plans[b][i] for i in range(10) for b in GROUPS if b in plans]
        assert len(ordered)==len(registry)==len(plans)*10
        save(L/'checked.json',dict(jobs=ordered,files=pins,groups=list(plans),excluded=sorted(oldids),configuration=cfg))
        return ordered
    jobs=refresh()
    assert len(jobs)>=30
    if mode=='check':return
    assert mode=='start' and free()
    dump(L/'launched',dict(pid=os.getpid(),start=time.time(),n=50))
    def status():
        save(L/'progress.json',dict(pid=os.getpid(),time=time.time(),api_slots=gate.SLOTS.base.count,
            active=[c['job'] for c in active.values()],done=done,errors=errors,waiting=[c['job'] for c in jobs if c['job'] not in started],
            preparing=[b for b in GROUPS if b not in plans],held=not free()))
    def run(c):
        a=ex.run_one(c)
        if a['status']=='scored':
            d=L/'runs'/c['job']/'parent/audit'
            t=read(d/'pair-transport.json')
            assert t['tokens']>0 and all(z['requested']==z['returned']==cfg['model'] and z['endpoint']==gate.ENDPOINT for z in t['versions'])
            assert read(d/'pair-identity.json')['source']==c['behavior']
        return a
    last=time.monotonic()
    status()
    with ThreadPoolExecutor(cfg['workers']) as pool:
        while True:
            if free() and len(plans)<5 and time.monotonic()-last>16:
                last=time.monotonic()
                if any(b not in plans and (H/f).exists() for b,f in GROUPS.items()):
                    try:jobs=refresh()
                    except Exception:
                        (L/'logs'/'pending-check.log').write_text(traceback.format_exc())
                        print('Pending catalog remains unadmitted, checking again next cycle',flush=True)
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
                    if len(active)>=16 or not free():break
                    assert all(sha(P(k))==v for k,v in pins.items())
                    assert not (L/'runs'/c['job']).exists()
                    counts[c['label']]+=1
                    started.add(c['job'])
                    active[pool.submit(run,c)]=c
                    status()
                    time.sleep(0.55)
            status()
            if not active and (len(done)==50 or not free()):break
            if active:wait(active,timeout=4,return_when=FIRST_COMPLETED)
            else:time.sleep(4)
    if free() and len(done)==50:save('complete.json',read('progress.json'))
if __name__=='__main__':
    with (H/'batch.lock').open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        schedule(sys.argv[1])
