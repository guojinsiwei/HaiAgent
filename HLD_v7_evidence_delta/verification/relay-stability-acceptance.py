"""Build the isolated RelayCore runtime and run offline or paid acceptance only."""
import concurrent.futures
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import stat
import subprocess
import sys
import threading
import time


HERE = Path(__file__).resolve().parent
HOME = Path('/mnt/sdb/home/lizh639')
ORIGINAL = HOME/'tb2-evidence-delta-relaycore-94a507f7cd4e-extra10-20261206-retry2'
ROOT = HOME/'tb2-evidence-delta-94a507f7cd4e-relay-stability-v5-20261206'
IMAGE = 'sha256:05b0dbe6263ac544ba7d508ddc84807df19ce7417c6d4824869eb9a987e8e2f8'
WORKERS = 8
LIMIT = 4


def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read(path):
    return json.loads(path.read_bytes())


def put(path,value):
    with path.open('x') as f:
        json.dump(value,f,indent=2)


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def events(path):
    return [json.loads(row) for row in path.read_text().splitlines()] if path.exists() else []


def serve(server):
    threading.Thread(target=server.serve_forever,daemon=True).start()
    return server


def offline():
    ROOT.mkdir(mode=0o700)
    recipe=load('recipe',HERE/'relay-stability-runtime.py')
    parent=read(ORIGINAL/'ready.json')['files']
    assert sha(ORIGINAL/'hld-new.tar.gz')==parent['hld-new.tar.gz']
    assert sha(ORIGINAL/'model_proxy.py')==parent['model_proxy.py']
    shutil.copy2(ORIGINAL/'model_proxy.py',ROOT/'model_proxy.py')
    (ROOT/'spending.py').write_text(recipe.spending((ORIGINAL/'spending.py').read_bytes()))
    changes=recipe.pack(ORIGINAL/'hld-new.tar.gz',ROOT/'hld-new.tar.gz')
    (ROOT/'runtime').mkdir()
    subprocess.run(['tar','-xzf',ROOT/'hld-new.tar.gz','-C',ROOT/'runtime','kz','node'],check=True)
    test='relay-stability-offline.mjs'
    shutil.copy2(HERE/test,ROOT/'runtime/kz'/test)
    test_result=subprocess.run(['docker','run','--pull=never','--rm','--network','none','--read-only',
        '--tmpfs','/tmp:rw,nosuid,nodev','--mount',f'type=bind,source={ROOT}/runtime,destination=/runtime,readonly',
        '--user',f'{os.getuid()}:{os.getgid()}','--entrypoint','/runtime/node/bin/node',IMAGE,
        '--test','/runtime/kz/'+test],capture_output=True,text=True,timeout=120)
    (ROOT/'offline-dsh.log').write_text(test_result.stdout+test_result.stderr)
    print(test_result.stdout+test_result.stderr,flush=True)
    test_result.check_returncode()
    ledger_cap_test()
    sources=['hld-new.tar.gz','spending.py','model_proxy.py']
    put(ROOT/'offline-passed.json',dict(passed=True,paid_calls=0,tool_execution_counts=[1,1],
        simulated_faults=4,workers=WORKERS,max_inflight=LIMIT,files={p:sha(ROOT/p) for p in sources},
        runtime_changes=changes,offline_test_sha256=sha(HERE/test),parent=str(ORIGINAL)))


def ledger_cap_test():
    spending=load('new_spending',ROOT/'spending.py')
    profile=read(ORIGINAL/'budget-profile.json')
    profile.update(jobs=[f'fixture-{n}' for n in range(WORKERS)],campaign_limit_microcny=8_000_000)
    ledger=spending.Ledger(ROOT/'offline-ledger.sqlite',profile)
    def reserve(n):
        try:
            ledger.reserve(dict(endpoint=profile['endpoint'],model=profile['model'],max_tokens=16384,
                arm='acceptance',id=f'fixture-{n}',job=f'fixture-{n}'))
            return 'reserved'
        except spending.BudgetError as exc:
            return exc.reason
    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        first=list(pool.map(reserve,range(WORKERS)))
    assert first.count('reserved')==LIMIT and first.count('waiting_for_inflight_usage')==WORKERS-LIMIT,first
    active=first.index('reserved')
    wait=first.index('waiting_for_inflight_usage')
    ledger.settle(dict(id=f'fixture-{active}',tokens=None))
    assert reserve(wait)=='reserved'
    with ledger.db() as db:
        assert dict(db.execute('SELECT state,count(*) FROM calls GROUP BY state'))=={'reserved':LIMIT,'unknown':1}
    for n in range(WORKERS):
        if first[n]=='reserved' and n!=active or n==wait:
            ledger.settle(dict(id=f'fixture-{n}',tokens=42))


def live():
    gate=read(ROOT/'offline-passed.json')
    assert gate['passed'] and all(sha(ROOT/name)==digest for name,digest in gate['files'].items())
    out=ROOT/'live'
    out.mkdir(mode=0o700)
    verify=read(ORIGINAL/'dependencies/ready.json')['files']
    assert sha(ORIGINAL/'dependencies/network_proxy.py')==verify['network_proxy.py']
    sys.path.insert(0,str(ROOT))
    proxy=load('network_proxy',ORIGINAL/'dependencies/network_proxy.py')
    spending=load('live_spending',ROOT/'spending.py')
    profile=read(ORIGINAL/'budget-profile.json')
    jobs_by_wave=[[f'wave-{wave}-worker-{i}' for i in range(WORKERS)] for wave in range(4)]
    profile.update(jobs=sum(jobs_by_wave,[]),campaign_limit_microcny=12_000_000)
    ledger=spending.Ledger(out/'spending.sqlite',profile)
    keyfile=Path.home()/'.config/hld-benchmark-credentials/relaycore-dpsk-236-20261205.key'
    st=keyfile.lstat()
    assert stat.S_ISREG(st.st_mode) and stat.S_IMODE(st.st_mode)==0o600 and st.st_uid==os.getuid()
    key=keyfile.read_text().strip()
    assert key.startswith('sk-') and not any(char.isspace() for char in key)
    driver=ROOT/'runtime/probe.mjs'
    shutil.copy2(HERE/'relay-long-stream.mjs',driver)
    token=secrets.token_urlsafe(32)
    network=serve(proxy.ThreadingHTTPServer((proxy.HOST,0),proxy.Handler))
    budget=serve(spending.server_for(ledger,token,proxy.HOST,0))
    proxy_url=f'http://{proxy.HOST}:{network.server_port}'
    env=dict(CAMPAIGN_BUDGET_REQUIRED='1',CAMPAIGN_BUDGET_ARM='acceptance',
        CAMPAIGN_BUDGET_TOKEN=token,CAMPAIGN_BUDGET_URL=f'http://{proxy.HOST}:{budget.server_port}')
    samples=[]
    stop=threading.Event()
    def sample():
        with sqlite3.connect(f'file:{out}/spending.sqlite?mode=ro',uri=True) as db:
            while not stop.is_set():
                totals=dict(db.execute('SELECT state,count(*) FROM calls GROUP BY state'))
                samples.append(totals.get('reserved',0))
                stop.wait(.15)
    sampler=threading.Thread(target=sample)
    sampler.start()
    def run(job):
        work=out/job
        work.mkdir(mode=0o700)
        cmd=['docker','run','--pull=never','--rm','-i','--read-only','--network','bridge',
            '--user',f'{os.getuid()}:{os.getgid()}','-e','HTTPS_PROXY='+proxy_url,'-e','HTTP_PROXY='+proxy_url,
            '-e','NO_PROXY=localhost,127.0.0.1,::1,10.123.0.1',
            '--mount',f'type=bind,source={ROOT}/runtime,destination=/runtime,readonly',
            '--mount',f'type=bind,source={work},destination=/probe-result',
            '--entrypoint','/runtime/node/bin/node',IMAGE,'--use-env-proxy',
            '--import','/runtime/kz/relay-tls-groups.mjs','/runtime/probe.mjs']
        result=subprocess.run(cmd,input=json.dumps(dict(key=key,budget=dict(env,CAMPAIGN_BUDGET_JOB=job))),
            capture_output=True,text=True,timeout=1150)
        if result.returncode:
            (work/'error.txt').write_text(result.stderr.replace(key,'[redacted]').replace(token,'[redacted]')[-3500:])
        rows=events(work/'provider-events.jsonl')
        with ledger.db() as db:
            states={lease:(state,cost) for lease,state,cost in db.execute('SELECT id,state,actual FROM calls WHERE job=?',(job,))}
        accepted=[e['lease'] for e in rows if e['event']=='settlement_accepted']
        response_headers=[e for e in rows if e['event']=='response_headers']
        actual=read(work/'verified.json') if (work/'verified.json').is_file() else None
        matched=bool(actual) and len(accepted)==3 and all(states[lease]==('settled',exchange['cost'])
            for lease,exchange in zip(accepted,actual['exchanges'],strict=True))
        wire=events(work/'relay-wire.jsonl')
        outcome=dict(job=job,passed=result.returncode==0 and matched,physical=len(states),settled=len(accepted),
            unknown=sum(s=='unknown' for s,_ in states.values()),header_responses=len(response_headers),
            traced=sum(bool(e['ids']) for e in response_headers),alpn=sorted({e['alpn'] for e in wire if e['event']=='connected'}),
            active_tool_receipt=bool(actual and actual['matchedToolResult']))
        print(json.dumps(outcome),flush=True)
        return outcome
    waves=[]
    try:
        for i,jobs in enumerate(jobs_by_wave):
            if i==2:time.sleep(60)
            with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
                waves.append(list(pool.map(run,jobs)))
            snapshot=ledger.status()
            if snapshot['halt_reason'] or sum(x['unknown'] for x in waves[-1])>=4:
                break
    finally:
        stop.set()
        sampler.join()
        for service in (network,budget):
            service.shutdown()
            service.server_close()
    jobs=[job for wave in waves for job in wave]
    peak=max(samples,default=0)
    status=ledger.status()
    report=dict(passed=len(waves)==4 and all(j['passed'] and j['unknown']==0 and j['alpn']==['h2']
        and j['header_responses']==j['traced']==3 for j in jobs) and peak==LIMIT and
        status['reserved_microcny']==0 and status['uncertain_microcny']==0 and
        any(j['active_tool_receipt'] for j in jobs),
        real=True,workers=WORKERS,request_limit=LIMIT,observed_peak=peak,
        jobs=jobs,spending=status,runtime_sha256=gate['files']['hld-new.tar.gz'],
        driver_sha256=sha(driver))
    put(out/'result.json',report)
    print('SUMMARY',json.dumps({k:v for k,v in report.items() if k!='jobs'}),flush=True)
    if not report['passed']:
        sys.exit(1)


if __name__=='__main__':
    with (HOME/'.tb2-evidence-relay-stability.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        {'offline':offline,'live':live}[sys.argv[1]]()
