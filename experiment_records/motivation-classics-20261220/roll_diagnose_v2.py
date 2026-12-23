"""Bounded synthetic transport diagnostics, counted in the formal experiment budget."""
import concurrent.futures as cf
import fcntl,os,sys,time,threading
from pathlib import Path
from wire import read,save,serial,now,sha,ROOT
from roll_recover import api,B,PLAN,accounting
from roll_seal import require
import roll_sse_v2 as sse

def paused():
    meta=read(B/'pre-stream2.json')
    state=read(B/'state.json')
    expected=meta['hold']
    require(expected['reason']=='repair SSE frame identity' and expected['plan']==PLAN and
            state['plan']==PLAN and state['pid']==expected['pid'] and not state['active'] and
            state['phase']=='paused','campaign not paused')
    require(not Path('/proc',str(expected['pid'])).exists(),'old dispatcher alive')
    require(all(sha((ROOT/k).read_bytes())==v for k,v in meta['graded'].items()),'score changed')
    return meta

def archive():
    meta=paused()
    p=B/'HOLD'
    done=B/'HOLD.stream2-drain'
    guard=meta['hold']
    if p.exists():
        current=read(p)
        if current!=guard:
            tail=[x for x in api.entries(B/'activity.jsonl') if x['at']<=current['at']][-6:]
            require(current==dict(reason='six engineering failures',at='2026-12-22T11:46:54.511002+00:00') and
                    len(tail)==6 and
                    guard['at']<=current['at']<=read(B/'state.json')['at'] and
                    all(x['error']=='inconsistent completion_id' and x['at']<guard['at'] for x in tail[:2]) and
                    all(x['job'] in meta['state']['active'] and x['error']=='held' and x['at']>=guard['at'] for x in tail[2:]),
                    'unrelated HOLD')
        require(not done.exists(),'additional HOLD')
        p.rename(done)
    require(done.exists() and not api.held(),'blocked')

def diagnose():
    api.B=api.deep.H=B
    with (B/'campaign.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        paused()
        cfg=read(B/'design.json')
        require(cfg['id']==PLAN and cfg['cfg']==api.CFG and cfg['batch_ceiling_cny']<=100 and
                sha(serial({k:v for k,v in cfg.items() if k!='id'}))==PLAN,'wrong config')
        require(all(sha((ROOT/k).read_bytes())==v for k,v in cfg['sources'].items()),'source drift')
        require(accounting()+1.99<cfg['batch_ceiling_cny'],'diagnostic budget')
        source=sha(serial({k:sha((ROOT/k).read_bytes()) for k in
                   ('roll_diagnose_v2.py','roll_sse_v2.py','roll_stream.py','roll_critic_check.mjs')}))
        folder=B/'repairs'/'sse2-diagnostics'/source
        folder.mkdir(mode=0o700,parents=True,exist_ok=False)
        api.route_check()
        archive()
        send=sse.transport(api,source)
        def sample(n):
            path=folder/str(n)
            path.mkdir()
            arm=('delta','high','rb')[n%3]
            msgs=[dict(role='system',content='Reply with a single short shell command only. Do not run it.'),
                  dict(role='user',content='In a sample Python repository, how would you display the name of the directory containing sample_%s.py?'%n)]
            meta=dict(arm=arm,task='synthetic-sse-'+str(n),temperature=1. if arm=='high' else .3,step=0,
                      role='transport_probe',attempt=1,trial=str(path.relative_to(B)),benchmark='SWE-Verified')
            require(not api.held(),'halted')
            out,r=send(path,meta,api.CFG,dict(messages=msgs,max_tokens=cfg['max_tokens']),time.monotonic()+240)
            if r.get('http') in (401,402,403,429) or r.get('error') in ('model mismatch','unexpected CDN','temperature mismatch'):
                api.pause(r.get('error','probe blocked'))
            print(n,r['event'],r.get('id_changes'),r.get('frames'),r.get('tokens'),r.get('error'),flush=True)
            return r
        results=[]
        with cf.ThreadPoolExecutor(4) as pool:
            for j in range(0,12,4):
                results+=list(pool.map(sample,range(j,j+4)))
                if api.held() or (len(results)>=4 and any(r.get('id_changes') for r in results) and
                                  sum(r['event']=='ok' for r in results)>=3):break
        summary=dict(at=now(),source=source,posts=len(results),ok=sum(r['event']=='ok' for r in results),
                     changes=sum(bool(r.get('id_changes')) for r in results),
                     accounted=sum(r['charge'] for r in results),uids=[r['uid']for r in results])
        save(folder/'results.json',summary)
        print(summary)

if __name__=='__main__':diagnose()
