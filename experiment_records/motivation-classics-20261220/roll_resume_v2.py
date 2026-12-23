"""Same frozen experiment, transport repair #2. Fresh attempts only for ungraded failed slots."""
import fcntl
import os
import sys
import threading
import subprocess
import time
from pathlib import Path

import roll_queue_v2 as queue
import roll_sse_v2 as stream
import roll_diagnose_v2 as diag
from roll_recover import formal,api,runner,supervise,accounting,B,PLAN,REPAIR as LEGACY
from roll_seal import require
from wire import ROOT,read,save,sha,serial,log,now

PATCH={f:sha((ROOT/f).read_bytes()) for f in ('roll_resume_v2.py','roll_stream.py','roll_critic_check.mjs',
    'roll_sse_v2.py','roll_queue_v2.py','roll_recover.py','roll_diagnose_v2.py','roll_repair_queue.py')}
REV=sha(serial(PATCH))
F=B/'repairs'/REV
DRAIN=B/'DRAIN'


def verify(plan):
    require(LEGACY==queue.LEGACY and plan['id']==PLAN and read(B/'design.json')==plan and
            sha(serial({k:v for k,v in plan.items() if k!='id'}))==PLAN,'campaign drift')
    require(all(sha((ROOT/k).read_bytes())==v for k,v in plan['sources'].items()),'source changed')
    require(read(B/'offline.json')['verified']==PLAN and plan['transport']==sha(api.DEEP.read_bytes()) and
            plan['cfg']==api.CFG and plan['batch_ceiling_cny']+plan['pilot_accounted_cny']<=100.,'guardrail drift')
    require(not api.held() and not DRAIN.exists(),'paused')
    require(read(B/'HOLD.stream2-drain').get('reason') in ('six engineering failures','repair SSE frame identity'),
            'missing maintenance record')
    diag.paused()
    counts=queue.precheck(runner,plan,REV)
    require(counts['scored']==read(B/'state.json')['scored'] and not counts['exhausted'],'precheck mismatch')
    print('campaign verified',counts,'release',REV,flush=True)
    return counts


def smoke(plan):
    counts=verify(plan)
    require(accounting()+.8<plan['batch_ceiling_cny'],'insufficient remaining budget')
    require(any(read(p)['ok']>=1 for p in (B/'repairs/sse2-diagnostics').glob('*/results.json')),
            'diagnostics required')
    F.mkdir(mode=0o700,parents=True,exist_ok=True)
    data=subprocess.check_output([os.environ['DELTA_NODE'],str(ROOT/'roll_critic_check.mjs')],
                         input=b'{"fixture":true}',timeout=20,cwd=ROOT,env={'PATH':os.environ['PATH'],'LANG':'C.UTF-8'})
    import json
    req=json.loads(data)
    require(req['payload']['stage']=='plan_checks' and len(data)>30000,'bad fixture')
    msg=[dict(role='system',content=req['system']),dict(role='user',content=serial(req['payload']).decode())]
    api.route_check()
    api.deep.call=stream.transport(api,REV)
    p=F/'probe'
    require(not p.exists(),'release already checked')
    client=api.Client(p,'delta','synthetic-index-copy',api.CFG,deadline=time.monotonic()+1200,cap=.8)
    out=client.ask(msg,.3,0,'critic',plan['max_tokens'])
    row=list(api.entries(p/'physical.jsonl'))[-1]
    require(row.get('done') and row['event']=='ok' and row['tokens']>0 and row['critic_validation']['ok']
            and row['returned']==api.CFG['model'] and not api.held(),'incomplete live probe')
    receipt=dict(release=REV,plan=PLAN,at=now(),sources=PATCH,prior=counts,reply=sha(out.encode()),
                 probe={k:row.get(k) for k in ('uid','headers_s','frames','finish_reason','id_changes',
                   'elapsed','tokens','critic_validation','returned','version','snapshot','fingerprint')})
    save(F/'probe-ok.json',receipt)
    print('probe',receipt['probe'],flush=True)


def install(plan,mem):
    counts=verify(plan)
    check=read(F/'probe-ok.json')
    require(check['sources']==PATCH and check['release']==REV and check['prior']==counts and
            runner.TOTAL==plan['batch_ceiling_cny'],'verification missing or changed')
    api.deep.call=stream.transport(api,REV)
    runner.launch=queue.create_launch(runner,PLAN,REV)
    # Only the dispatcher sees DRAIN. Hard stops, route and budget holds affect all workers.
    held=api.held
    api.held=lambda: held() or (threading.current_thread() is threading.main_thread() and DRAIN.exists())
    log(B/'repair-launch.jsonl',dict(at=now(),repair=REV,plan=PLAN,pid=os.getpid(),prior=accounting()))
    supervise(plan,mem)


if __name__=='__main__':
    os.umask(0o077)
    if sys.argv[1:]==['--smoke']:
        with (B/'campaign.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            runner.B=api.B=api.deep.H=B
            smoke(read(B/'design.json'))
    elif sys.argv[1:]==['--run']:
        runner.supervise=install
        formal.formal()
    else:raise SystemExit('use --smoke or --run')
