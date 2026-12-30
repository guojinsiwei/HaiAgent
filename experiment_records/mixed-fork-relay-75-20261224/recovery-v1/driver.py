"""Recover only the eight terminal, ungraded branches from the recorded RelayCore mismatch."""
from pathlib import Path
import sys, json, os, time, fcntl
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
R=Path(__file__).resolve().parent
B=R.parent
sys.path.insert(0,str(B))
from infra_tb import read,save,sha,serial,now,log
import dispatch,host,fork_gate as g,gate_repair as repair
from fork_gate import require
PLAN='f40ca28bff0cf287dcfd1def1d00b013758159e82b003bba819d82244eae1922'
BAD='871b2e63bfef444095d7a89d0c9d91d2'
OLD=R/'interrupted-original.json'
HOLD=R/'original-HOLD.json'
RESTART=B/'restarts'/'02'

def verify():
    require(B==Path('/EXAMPLE_WORKSPACE/motivation-classics-20261220/mixed-fork-relay-75-20261224')==Path.cwd(),'path')
    plan,pts,mem=dispatch.prepare()
    require(plan==read(B/'design.json') and plan['id']==PLAN and read(B/'verified.json')['plan']==PLAN,'frozen design drift')
    jobs=list(dispatch.jobs(plan,pts))
    require([j for p,j in jobs]==read(B/'schedule.json') and len(jobs)==75,'queue drift')
    require(all(not (d/n).exists() for d in [B,B.parent] for n in ('DRAIN','STOP','USER-STOP','PAID_START_HOLD')) and not (B.parent/'HOLD').exists(),'independent stop')
    return jobs,mem

def audit(jobs):
    require(not (B/'end.json').is_symlink() and read(B/'end.json')['plan']==PLAN,'original dispatch')
    require((B/'HOLD').is_file() and not (B/'HOLD').is_symlink(),'missing provider hold')
    h=read(B/'HOLD')
    require((h['uid'],h['error'],h['plan'],h['reason'])==(BAD,'thinking on',PLAN,'provider-mismatch'),'other hold')
    failed={};bad=[];graded=[]
    for p,j in jobs:
        d=B/'runs'/j['id']
        if not d.exists():continue
        require(read(d/'job.json')==j and d.resolve()==d,'previous job mismatch')
        if (d/'audit/official.json').exists():
            require(not (d/'engineering.json').exists(),'mixed grade')
            graded.append(j['id']);continue
        require(not (d/'solved.json').exists() and (d/'engineering.json').is_file(),'not proven terminal failure')
        err=read(d/'engineering.json')['error']
        m=read(d/'meter.json')
        require(m['failed'] and m['error']==err and err in ('on hold','thinking on'),'another error')
        events=host.lines(d/'physical.jsonl')
        starts=[v['uid'] for v in events if v['event']=='start']
        ends=[v for v in events if v['event']!='start' and v['posted']]
        require(sorted(starts)==sorted(v['uid'] for v in ends) and len(ends)==m['physical']
                and all(not v['unknown'] for v in ends) and sum(v['tokens'] for v in ends)==m['tokens'],'unreconciled usage')
        bad.extend(v for v in ends if v['uid']==BAD)
        failed[j['id']]=dict(reason=err,task=j['task'],arm=j['arm'],repeat=j['repeat'],tokens=m['tokens'],physical=m['physical'])
    require(len(graded)==1 and len(failed)==8 and len(bad)==1 and repair.recoverable(bad[0],.8),'unexpected incident')
    return dict(plan=PLAN,failed=failed,retained=graded,hold=h,source_hash=sha((R/'gate_repair.py').read_bytes()))

def test():
    import tempfile
    from unittest.mock import patch
    jobs,mem=verify()
    a=audit(jobs)
    p,j=next((p,j) for p,j in jobs if j['id'] in a['failed'] and a['failed'][j['id']]['reason']=='thinking on')
    d=B/'runs'/j['id']
    row=next(v for v in host.lines(d/'physical.jsonl') if v['uid']==BAD and v['event']=='error')
    assert not any(repair.recoverable(dict(row,**delta),.8) for delta in [
        {'unknown':True},{'posted':False},{'done':False},{'temperature':1.2},{'reply_sha':'delivered'},
        {'toolnames':['bash']},{'tokens':0},{'returned':'different'},{'http':400},{'route':{}}])
    g._respond_one=repair._respond_one
    for fails in [0,1,3,4]:
        with tempfile.TemporaryDirectory(dir=R) as t:
            out=Path(t)
            (out/'audit').mkdir()
            save(out/'audit/solver-start.json',dict(monotonic=time.monotonic()))
            attempts=[]
            def simulate(payload,ctx,role):
                i=len(attempts);attempts.append(sha(serial(payload)))
                info=dict(row,uid='mock'+str(i),logical=1,retry=i,body_sha=attempts[-1])
                if i<fails:
                    log(out/'physical.jsonl',info)
                    raise repair.client.RelayError('thinking on')
                log(out/'physical.jsonl',dict(info,event='ok',error=None,reasoning_present=False))
                return dict(id='mock',model=repair.CFG['model'],choices=[dict(message=dict(content='ok',tool_calls=[]))],usage=row['usage'])
            state=g._state(7200)
            with patch.object(repair.client,'send',simulate),patch.object(repair,'held',return_value=False),patch.object(repair.time,'sleep'),patch.object(repair,'_halt',side_effect=AssertionError('global halt')):
                try:
                    y=g._respond(dict(j,attempt=2),out/'audit',False,state,dict(role='solver',number=1,max_tokens=16384,tools=[],messages=[]))
                    assert fails<4 and y['content']=='ok' and not y['calls']
                except RuntimeError as e:
                    assert fails==4 and 'four attempts' in str(e)
            assert len(set(attempts))==1 and state['count']==min(4,fails+1) and state['decisions']==1
            assert state['tokens']==len(attempts)*row['tokens'] and not (out/'audit/device/tools.jsonl').exists()
    save(R/'checked.json',a)
    print('checked',len(a['failed']),len(a['retained']),sum(v['tokens'] for v in a['failed'].values()),'metered; 14 tests OK')

def launch():
    jobs,mem=verify()
    require(not HOLD.exists() and not OLD.exists() and not RESTART.exists(),'already started')
    a=audit(jobs)
    require(a==read(R/'checked.json'),'test before launch')
    require(not any((B/name).is_symlink() for name in ['restarts','runs']),'path drift')
    import route
    con,rt=route.connect('/v1/chat/completions')
    try:
        require(rt['peer']==con.sock.getpeername()[0]=='offline-peer-10.invalid' and not rt['fallback'],'route check')
    finally:con.close()
    g._respond_one=repair._respond_one
    pending=[]
    for p,j in jobs:
        if j['id'] in a['retained']:continue
        again=j['id'] in a['failed']
        folder=RESTART if again else B/'runs'
        require(not (folder/j['id']).exists(),'duplicate')
        pending.append((folder,p,dict(j,attempt=2) if again else j))
    require(len(pending)==74,'unexpected queue length')
    RESTART.mkdir(parents=True)
    save(OLD,a)
    save(R/'plan.json',dict(at=now(),pid=os.getpid(),plan=PLAN,gate=a['source_hash'],jobs=[j for _,_,j in pending],route=rt))
    require(read(B/'HOLD')==a['hold'],'hold changed')
    (B/'HOLD').rename(HOLD)
    require(not g.held(),'another hold')
    with ThreadPoolExecutor(max_workers=8) as pool:
        todo={pool.submit(dispatch.execute,folder,p,j,mem):j for folder,p,j in pending}
        for f in as_completed(todo):
            j=todo[f]; res=f.result()
            log(R/'progress.jsonl',dict(at=now(),job=j['id'],arm=j['arm'],task=j['task'],repeat=j['repeat'],attempt=j['attempt'],outcome=res if isinstance(res,str) else res['score']))
    save(R/'end.json',dict(plan=PLAN,at=now(),counts=Counter(str(r['outcome']) for r in host.lines(R/'progress.jsonl'))))

if __name__=='__main__':
    os.umask(0o077)
    with (B/'queue.lock').open('a') as a,(B/'campaign.lock').open('a') as b:
        for f in [a,b]:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        {'test':test,'launch':launch}[sys.argv[1]]()
