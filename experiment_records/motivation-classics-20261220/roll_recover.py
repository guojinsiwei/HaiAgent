"""Maintenance release for the sealed rollout. Never rescore or re-solve a graded branch."""
import fcntl
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import roll_formal as formal
import roll_repair_queue as queue
import roll_stream as stream
from wire import ROOT, read, save, sha, serial, log, now
from roll_seal import require

B, runner, api = formal.B, formal.runner, formal.api
PLAN='080e3d1db8af6f578096e91c94090421238d58ca903600b54d1fb2d73b59c4b4'
SOURCES=['roll_recover.py','roll_repair_queue.py','roll_stream.py','roll_critic_check.mjs']
PATCH={k:sha((ROOT/k).read_bytes()) for k in SOURCES}
REPAIR=sha(serial(PATCH))
M=B/'repairs'/REPAIR
M.mkdir(parents=True,exist_ok=True,mode=0o700)


def verify():
    plan=read(B/'design.json')
    require(sha(serial({k:v for k,v in plan.items() if k!='id'}))==plan['id']==PLAN,'plan drift')
    require(read(B/'offline.json')['verified']==PLAN,'offline seal drift')
    require(all(sha((ROOT/k).read_bytes())==v for k,v in plan['sources'].items()),'original source drift')
    require(plan['transport']==sha(api.DEEP.read_bytes()) and plan['cfg']==api.CFG,'wrong client')
    require(plan['pilot_accounted_cny']+plan['batch_ceiling_cny']<=100.,'budget drift')
    state,prior=read(B/'state.json'),read(B/'pre-sse.json')
    require(state['phase']=='paused' and not state['active'] and state['plan']==PLAN,'not drained')
    require(not Path('/proc',str(prior['state']['pid'])).exists(),'old PID still exists')
    for path,digest in prior['graded'].items():
        require(sha((ROOT/path).read_bytes())==digest,'old official record changed')
    runner.B=api.B=api.deep.H=B
    counts=queue.precheck(runner,plan)
    require(counts['scored']==state['scored'] and not counts['exhausted'],'ledger mismatch')
    print('verified',REPAIR,counts,flush=True)
    return plan


def release():
    p=B/'HOLD'
    if p.exists():
        guard=read(B/'pre-sse.json')['hold']
        require(guard['plan']==PLAN and guard['reason']=='SSE maintenance for 235s response timeouts'
                and read(p)==guard and not (B/'HOLD.sse-maintenance').exists(),'unrelated HOLD')
        p.rename(B/'HOLD.sse-maintenance')
    require(not api.held() and read(B/'HOLD.sse-maintenance')==read(B/'pre-sse.json')['hold'],'blocked')


def accounting():
    last={}
    for f in B.rglob('physical.jsonl'):
        for r in api.entries(f):
            last[r['uid']]=r.get('charge',r['reserve'])
    return sum(last.values())


def probe(plan):
    p=M/'probe'
    require(not p.exists(),'probe already started')
    require(accounting()+.8<plan['batch_ceiling_cny'],'no probe budget')
    data=subprocess.check_output([os.environ['DELTA_NODE'],str(ROOT/'roll_critic_check.mjs')],
                                 input=b'{"fixture":true}',timeout=20,cwd=ROOT,
                                 env={'PATH':os.environ['PATH'],'LANG':'C.UTF-8'})
    fixture=json.loads(data)
    require(fixture['payload']['stage']=='plan_checks' and len(data)>30000,'bad fixture')
    messages=[dict(role='system',content=fixture['system']),dict(role='user',content=serial(fixture['payload']).decode())]
    api.route_check()
    release()
    api.deep.call=stream.transport(api,REPAIR)
    c=api.Client(p,'delta','synthetic-index-copy',api.CFG,deadline=time.monotonic()+1200,cap=.8)
    text=c.ask(messages,.3,0,'critic',plan['max_tokens'])
    r=list(api.entries(p/'physical.jsonl'))[-1]
    require(r['event']=='ok' and r.get('done') and r['mode']=='sse' and r['critic_validation']['ok']
            and r['returned']==plan['cfg']['model'] and not r.get('unknown') and r['tokens']>0,'bad probe')
    require(not api.held(),'hold during probe')
    receipt=dict(at=now(),repair=REPAIR,fixture=sha(data),result=sha(text.encode()),
                 summary={k:r.get(k) for k in ('uid','mode','done','frames','http','headers_s','first_content_s',
                   'elapsed','tokens','critic_validation','requested','returned','version','snapshot','fingerprint')})
    save(M/'probe-ok.json',receipt)
    print('probe',receipt,flush=True)


def install(plan,mem):
    require(read(B/'design.json')==plan and runner.TOTAL==plan['batch_ceiling_cny'],'changed experiment')
    require(read(M/'probe-ok.json')['repair']==REPAIR and not api.held(),'unverified or held')
    api.deep.call=stream.transport(api,REPAIR)
    runner.launch=queue.create_launch(runner,PLAN,REPAIR)
    log(B/'repair-launch.jsonl',dict(at=now(),repair=REPAIR,plan=PLAN,pid=os.getpid(),prior=accounting()))
    supervise(plan,mem)


supervise=runner.supervise
if __name__=='__main__':
    os.umask(0o077)
    action,=sys.argv[1:]
    if action in ('--check','--probe'):
        with (B/'campaign.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            plan=verify()
            if action=='--check':
                save(M/'offline.json',dict(at=now(),plan=PLAN,sources=PATCH,repair=REPAIR,
                       prior=accounting(),cap=plan['batch_ceiling_cny']))
            else:
                require(read(M/'offline.json')['sources']==PATCH,'check patch first')
                probe(plan)
    elif action=='--run':
        # formal() takes the original nonblocking campaign lock, revalidates
        # sources, Docker images, prefix history, memory and pilot charges.
        require(read(M/'offline.json')['sources']==PATCH and read(M/'probe-ok.json')['repair']==REPAIR,'missing release')
        runner.supervise=install
        def guarded(plan,mem):
            require(verify()==plan,'identity drift')
            install(plan,mem)
        runner.supervise=guarded
        sys.argv[1:]=['--run']
        formal.formal()
    else:
        raise SystemExit('use --check, --probe or --run')
