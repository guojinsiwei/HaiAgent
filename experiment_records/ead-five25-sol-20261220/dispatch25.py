from deep import *
import concurrent.futures as cf,traceback,subprocess as sp
from collections import Counter,defaultdict

def events(p):
    if not p.exists():return []
    with p.open('rb') as f:return [json.loads(line)for line in f if line.endswith(b'\n')]
def totals(folder):
    physical=events(folder/'physical.jsonl')
    started={x['uid']for x in physical if x['event']=='start'}
    done=[x for x in physical if x['event']!='start']
    ok=[x for x in done if x['event']=='ok']
    return dict(requests=len(started),complete=len(ok),unknown=sum(bool(x.get('unknown'))for x in done),
      pending=len(started-{x['uid']for x in done}),spent=sum(x['charge']for x in done),failed=len(done)-len(ok),
      tokens=sum(x.get('tokens',0)for x in done),versions=sorted({str([x['returned'],x['version'],x['snapshot'],x['fingerprint']])for x in ok}),
      reasoning_tokens=sum(x.get('reasoning_tokens') or 0 for x in done), with_reason=sum(bool(x.get('reasoning_present'))for x in done),
      peers=sorted({x['route']['peer']for x in ok}),
      roles=dict(Counter(x['role']for x in ok)),temps=[x['temperature']for x in ok if x['role']=='solver'][:11],
      tools=len(events(folder/'audit/tools.jsonl')))
def dispatch(root,plan,experiment,rows,make,invoke,evaluate):
    assert plan['cfg']==dict(group='normal',model='deepseek-v4.1-flash-1214',account_reasoning=True)
    test=read(H/'dispersion/tool/result.json')
    assert test['models']==[plan['cfg']['model']]and test['prefix']==8 and test['normalized_one_sided_p']['overlap_decrease']<.01
    assert read(H/'smoke.json')['passed']==10 and read(H/'canary.json')['passed']==2
    if held():raise RuntimeError('held')
    conn,proof=route.connect();conn.close()
    runs=root/'runs'
    # A second coordinator may only fill completely unattempted slots after a clean exit.
    manifest=root/'campaign.json'
    schedule=[make(row,a,'official')for row in rows for a in plan['arms']]
    assert len(set(x['id'] for x in schedule))==len(schedule)==50
    if manifest.exists():
        lock=read(manifest)
        assert lock['experiment']==experiment and lock['schedule']==schedule and lock['dispatch']==sha(P(__file__).read_bytes())
        for job in schedule:
            d=runs/job['id']
            if d.exists() and not (d/'outcome.json').exists():raise RuntimeError('unreconciled trial '+str(d))
    else:
        assert not runs.exists()
        save(manifest,dict(experiment=experiment,plan=plan,started=now(),schedule=schedule,proof=proof,dispatch=sha(P(__file__).read_bytes())))
        runs.mkdir()
    print('START',now(),experiment,len(schedule),proof['peer'],os.getpid(),flush=True)
    def work(job):
        arm=job['arm'];folder=runs/job['id'];audit=folder/'audit'
        if folder.exists()or held():return
        if any(sha(P(k).read_bytes())!=v for k,v in plan['files'].items()):raise RuntimeError('implementation changed')
        folder.mkdir()
        save(folder/'job.json',job)
        info=dict(arm=arm,task=job['task'],id=job['id'],experiment=experiment,started=now())
        try:
            print('BEGIN',now(),arm,job['task'],flush=True)
            def solve(spec):
                save(folder/'solver-start.json',dict(time=now(),image=spec['image'],workspace=spec['workspace']))
                r=invoke(job,audit,spec)
                save(folder/'solver-end.json',dict(time=now()))
                return r
            environment=evaluate(job,audit,folder/'scratch',solve)
            score=read(audit/'official.json')
            meter=read(folder/'meter.json')
            info.update(totals(folder))
            assert score['id']==job['task']and score['score'] in (0,1)
            assert 0<info['requests']<=400 and info['pending']==0 and info['complete']==meter['logical'] and not meter['failed']
            assert info['temps'] and all(t==(curve(i)if arm=='ead'else .3)for i,t in enumerate(info['temps']))
            info.update(status='scored',score=score['score'],environment=environment)
        except Exception as e:
            (folder/'engineering.log').write_text(traceback.format_exc())
            info.update(status='engineering',error=redact(str(e)),**totals(folder))
        info.update(finished=now())
        save(folder/'outcome.json',info)
        print(info['status'],now(),arm,job['task'],info.get('score',info.get('error')),info['tokens'],flush=True)
    with cf.ThreadPoolExecutor(8) as pool1,cf.ThreadPoolExecutor(8)as pool2:
        pools=dict(zip(plan['arms'],(pool1,pool2)))
        futures=[pools[j['arm']].submit(work,j)for j in schedule]
        for future in cf.as_completed(futures):future.result()
    save(root/'dispatch-end.json',dict(time=now(),experiment=experiment,held=held()))
    print('END',now(),flush=True)

def status():
    jobs=read(H/'campaign.json')['schedule']
    result={}
    for j in jobs:
        d=H/'runs'/j['id']
        if not d.exists():continue
        end=d/'outcome.json'
        r=read(end) if end.exists() else dict(status='grading' if (d/'solver-end.json').exists()else 'running'if(d/'solver-start.json').exists()else'init',**totals(d))
        result[j['task'],j['arm']]=r
        print(j['arm'],j['task'],r['status'],r.get('score','-'),r['requests'],r['complete'],r['tools'],r['failed'],r.get('error','')[:95])
    for arm in ('ead','delta_v4'):
        rs=[r for (_,a),r in result.items()if a==arm]
        print(arm,dict(Counter(r['status']for r in rs)),'passed',sum(r.get('score',0)for r in rs),'paid',sum(r['requests']for r in rs),
            'versions',set(v for r in rs for v in r['versions']),'peers',set(v for r in rs for v in r['peers']),
            'first temperatures',max([r['temps']for r in rs],key=len,default=[]),'roles',sum((Counter(r['roles'])for r in rs),Counter()))
if __name__=='__main__':status()

