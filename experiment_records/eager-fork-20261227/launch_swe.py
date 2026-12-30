"""Bound one real, isolated DSH trajectory to each EAGer plan leaf."""
import os,sys,time,fcntl,threading,json,traceback,concurrent.futures as cf,collections
from pathlib import Path
from seed import B,D,M,N,client,gate,group,planload,sha,serial,save,read,log,redact,require,now,core
if N==8:import tba_backend as backend
else:import swe_backend as backend
from settings200 import CFG
from eager_transport import FP

def validate(plan,pts):
    cfg=read(D/'frozen.json')
    require(cfg['id']==plan['id'] and cfg['M']==M and cfg['temperature']==core.T and
            all(sha((client.CTRL/k).read_bytes())==x for k,x in cfg['files'].items()),'algorithm drift')
    require(read(D/'complete.json')['plan']==plan['id'],'wrong completion')
    allocation=read(D/'allocation.json')
    expected={}
    for counts in allocation['counts'].values():expected.update(core.allocate(counts,M))
    require(expected==allocation['extra'],'wrong allocation')
    budget=collections.Counter()
    leaves={}
    events={ (x['point'],x['phase']):x for x in (json.loads(l) for l in (D/'events.jsonl').read_bytes().splitlines())}
    cost=0.;tokens=0
    for p in pts:
        key=p['id']
        leaves[key]=[]
        for phase,maxn in [('initial',M),('adapt',expected.get(key,0))]:
            if not maxn:continue
            folder=D/key/phase
            tree=read(folder/'tree.json')
            ev=events[key,phase]
            require(ev['tree_sha']==sha(serial(tree)) and tree['limit']==maxn and
                    ev['count']==len(tree['leaves'])<=maxn and
                    (phase!='initial' or allocation['counts'][group(p)][key]==ev['count']),'tree drift')
            rows=[json.loads(l) for l in (folder/'physical.jsonl').read_bytes().splitlines()]
            if (folder/'settlement.json').is_file():
                s=read(folder/'settlement.json')
                uid=s['failed_uid']
                require(uid=='48cdb7d3999e48c6a4154ed18de295cf' and len([r for r in rows if r['uid']==uid])==2
                  and any(r['uid']==uid and r['event']=='error' and r['usage']['completion_tokens']==0
                  and r['usage']['total_tokens']==s['tokens']==8568 for r in rows),'wrong settlement')
                rows=[r for r in rows if r['uid']!=uid]
                tokens+=s['tokens'];cost+=s['charge']
            starts=[r['uid']for r in rows if r['event']=='start']
            replies={r['uid']:r for r in rows if r['event']=='ok'}
            require(list(replies)==starts and len(rows)==2*len(starts) and len(replies)==2*ev['count']-1,
                    'planning requests incomplete')
            for r in replies.values():
                require(r['point']==key and r['plan']==plan['id'] and r['task']==p['task'] and r['posted']
                    and r['returned']==r['requested']==CFG['model'] and r['fingerprint']==FP
                    and r['route']['peer']=='offline-peer-8.invalid' and r['route']['fallback'] is False
                    and r['source_sha']==plan['inputs'][key+'/high'] and r['tokens']>0
                    and not r['unknown'] and r['http']==200,'bad planning proof')
                tokens+=r['tokens'];cost+=r['charge']
            for z in tree['leaves']:
                require(set(z['calls'])<=replies.keys(),'unknown ancestor')
                leaf=read(folder/(z['leaf']+'.json'))
                require(z['plan']==leaf['prefix']+leaf['text'] and leaf['uid']==z['calls'][-1],
                        'unaligned leaf')
                leaves[key].append(dict(z,phase=phase,input_sha=plan['inputs'][key+'/high'],
                    tree_sha=ev['tree_sha'],text_sha=sha(z['plan'].encode()),task=p['task'],point=key))
            budget[group(p)]+=len(tree['leaves'])
    require(all(0<v<=M*len(allocation['counts'][k]) for k,v in budget.items()),'too many candidates')
    return leaves,dict(tree_tokens=tokens,tree_cost=cost,branches=budget)

def install(leaves):
    gate._pool=threading.BoundedSemaphore(N)
    original=gate._call
    def wrapped(directory,state,meta,msg):
        out=Path(directory)
        key=out.parents[2].name
        n=int(out.parents[1].name)
        leaf=leaves[key][n]
        require(meta['task']==leaf['task'] and meta['arm']=='high','wrong arm')
        meta=dict(meta,method='eager-adapt',eager_leaf=leaf['leaf'],eager_phase=leaf['phase'],
                  eager_plan_sha=leaf['text_sha'],eager_tree=leaf['tree_sha'],eager_repeat=n)
        if meta['role'] in gate.SOLVER and meta['step']==0:
            require(sha(serial(msg))==leaf['input_sha'],'wrong initial input')
            messages=list(msg['messages'])+[dict(role='assistant',content=leaf['plan']),
                dict(role='user',content='Resume the task using the available tools. The proposed plan has not yet been executed.')]
            msg=dict(msg,messages=messages)
            save(out/'injected.json',dict(task=leaf['task'],source=leaf['input_sha'],plan_sha=leaf['text_sha'],
                 request_sha=sha(serial(msg)),parent_requests=leaf['calls'],leaf=leaf['leaf'],at=now()))
        ans,row=original(directory,state,meta,msg)
        if row.get('http')==200 and row.get('done') and (row.get('returned')!=CFG['model'] or row.get('fingerprint')!=FP):
            gate._halt('eager-provider-drift',row)
            raise RuntimeError('provider changed')
        return ans,row
    gate._call=wrapped

def dispatch(plan,pts,leaves,totals):
    jobs=[(p,n) for n in range(max(map(len,leaves.values()))) for p in pts if n<len(leaves[p['id']])]
    def folder(p,n):
        return B/'runs'/p['id']/str(n)/'high'/'attempt-01'
    def one(p,n):
        out=folder(p,n)
        try:
            require(not gate.held() and not out.exists(),'stopped or duplicate')
            result=backend.execute(plan,p,n,out)
            require(read(out/'injected.json')['plan_sha']==leaves[p['id']][n]['text_sha'],'missing injection')
            return dict(scored=True,**result)
        except Exception as e:
            return dict(scored=False,error=redact(str(e)),stack=[(Path(x.filename).name,x.lineno) for x in traceback.extract_tb(e.__traceback__)])
    q=collections.deque(jobs)
    live={};count=passed=0;bad=[]
    def state(phase):
        save(B/'state-eager.json',dict(at=now(),plan=plan['id'],phase=phase,workers=N,total=len(jobs),
            waiting=len(q),running=[(p['task'],n) for p,n in live.values()],graded=count,passed=passed,
            review=bad,spent_including_trees=gate.spent(),**totals))
    started=dict(at=now(),plan=plan['id'],experiment=B.name,method='EAGer-adapt',worker_limit=N,api_limit=N,
                pid=os.getpid(),expected=len(jobs),launcher=sha(Path(__file__).read_bytes()),**totals)
    with (B/'started.json').open('xb') as f:f.write(serial(started))
    print(started,flush=True)
    with cf.ThreadPoolExecutor(N) as pool:
        while q or live:
            while q and len(live)<N and not gate.held():
                p,n=q.popleft()
                live[pool.submit(one,p,n)]=(p,n)
            state('running')
            if not live:break
            done,_=cf.wait(live,timeout=5,return_when=cf.FIRST_COMPLETED)
            for f in done:
                p,n=live.pop(f);rec=f.result()
                entry=dict(task=p['task'],n=n,point=p['id'],at=now(),**rec)
                log(B/'events-eager.jsonl',entry)
                print(entry,flush=True)
                if rec['scored']:count+=1;passed+=rec['score']
                else:bad.append((p['task'],n))
            if len(bad)>=3 and not count and not gate.held():gate._halt('startup errors')
    state('complete' if count==len(jobs) else 'needs_review')
def main():
    lock=(B/'eager.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    require(not gate.held() and not (B/'started.json').exists() and not (B/'runs').exists(),'duplicate or stopped')
    for _ in range(900):
        if (D/'complete.json').exists():break
        require(not gate.held() and not list(D.glob('*/*/error.json')),'planning on hold')
        time.sleep(2)
    plan,pts=backend.prepare()
    require(plan==planload(),'drift')
    leaves,totals=validate(plan,pts)
    install(leaves)
    if '--check' in sys.argv:
        print('VERIFIED',len(pts),dict(totals),flush=True)
        return
    client.install()
    dispatch(plan,pts,leaves,totals)
if __name__=='__main__':main()
