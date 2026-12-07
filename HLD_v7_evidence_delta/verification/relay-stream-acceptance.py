"""Verify production transport on one and eight real conversations, keeping historical trials intact."""
import concurrent.futures
import fcntl
import hashlib
import io
import importlib.util
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading


HOME = Path('/mnt/sdb/home/lizh639')
ORIGINAL = HOME / 'tb2-evidence-delta-relaycore-94a507f7cd4e-extra10-20261206'
PREVIOUS = ORIGINAL.with_name(ORIGINAL.name + '-retry1')
FIRST_CHECK = ORIGINAL.with_name(ORIGINAL.name + '-stream-check')
H2_FIRST = ORIGINAL.with_name(ORIGINAL.name + '-stream-check-h2-v2')
CHECK = ORIGINAL.with_name(ORIGINAL.name + '-stream-check-h2-v3')
NEW = ORIGINAL.with_name(ORIGINAL.name + '-retry2')
IMAGE = 'sha256:05b0dbe6263ac544ba7d508ddc84807df19ce7417c6d4824869eb9a987e8e2f8'
PROXY_PIN = '1b4d0b2cf015a7e41310e57cfc056e8b8c416ba5bcd17c87ef8d24dd6235055e'
MSS = 1100


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    with path.open('x') as stream:
        json.dump(value, stream, indent=2)


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def replace(source, old, new):
    assert source.count(old) == 1, old
    return source.replace(old, new)


def seal_check(root):
    pins = read(root/'ready.json')['files']
    for name, digest in pins.items():
        assert sha(root/name) == digest, name
    return pins


def patched_proxy():
    path = PREVIOUS/'model_proxy.py'
    assert sha(path) == PROXY_PIN
    return replace(path.read_text(), 'stream.connect(address);stream.settimeout(None);return stream',
        ''' 
                if host == 'api.relaycore.cn' and port == 443:
                    stream.setsockopt(socket.IPPROTO_TCP, socket.TCP_MAXSEG, 1100)
                stream.connect(address)
                stream.settimeout(None)
                return stream''')


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def add_h2(runtime):
    name = 'kz/relay-h2.mjs'
    module = Path(__file__).with_name('relay-h2.mjs').read_bytes()
    seen = False
    with tarfile.open(PREVIOUS/'hld-new.tar.gz','r|gz') as source, tarfile.open(str(runtime),'w|gz',compresslevel=2) as out:
        for item in source:
            assert item.name != name
            body = source.extractfile(item) if item.isfile() else None
            if item.name == 'kz/relay-tls-groups.mjs':
                assert not seen
                data = body.read() + b"\nawait import('./relay-h2.mjs');\n"
                body = io.BytesIO(data)
                item.size = len(data)
                seen = True
            out.addfile(item,body)
        assert seen
        header = tarfile.TarInfo(name)
        header.size = len(module)
        out.addfile(header,io.BytesIO(module))


def earlier_probe_spending(root, count):
    previous = load_module('earlier_spending',PREVIOUS/'spending.py')
    import sqlite3
    path=root/'spending.sqlite'
    with sqlite3.connect(f'file:{path}?mode=ro',uri=True) as db:
        profile=json.loads(db.execute("select value from meta where key='profile'").fetchone()[0])
        assert db.execute('SELECT count(*) FROM calls').fetchone()[0]==count
        assert (root/'probe-single/verified.json').is_file()
        view = object.__new__(previous.Ledger)
        view.limit = profile['campaign_limit_microcny']
        return view._status(db)


def run_gate():
    CHECK.mkdir(mode=0o700)
    pins = seal_check(PREVIOUS)
    seal_check(PREVIOUS/'dependencies')
    (CHECK/'model_proxy.py').write_text(patched_proxy())
    sys.path.insert(0, str(CHECK))
    proxy = load_module('original_connect_handler', PREVIOUS/'dependencies/network_proxy.py')
    # Assert the real dependency handler dials with the patched socket option.
    with proxy.connect('api.relaycore.cn',443) as s:
        actual_mss = s.getsockopt(socket.IPPROTO_TCP, socket.TCP_MAXSEG)
        assert 0 < actual_mss <= MSS
    network = proxy.ThreadingHTTPServer((proxy.HOST,0),proxy.Handler)
    threading.Thread(target=network.serve_forever,daemon=True).start()
    spending = load_module('original_spending', PREVIOUS/'spending.py')
    profile = read(PREVIOUS/'budget-profile.json')
    jobs = ['probe-single'] + ['probe-eight-' + str(i) for i in range(8)]
    earlier = [earlier_probe_spending(FIRST_CHECK,4),earlier_probe_spending(H2_FIRST,25)]
    assert all(s['reserved_microcny']==0 for s in earlier)
    profile.update(jobs=jobs, campaign_limit_microcny=5_000_000-sum(s['settled_microcny']+s['uncertain_microcny'] for s in earlier))
    ledger = spending.Ledger(CHECK/'spending.sqlite',profile)
    budget_token = secrets.token_urlsafe(32)
    service = spending.server_for(ledger,budget_token,proxy.HOST,0)
    threading.Thread(target=service.serve_forever,daemon=True).start()
    keyfile = Path.home()/'.config/hld-benchmark-credentials/relaycore-dpsk-236-20261205.key'
    st = keyfile.lstat()
    assert stat.S_ISREG(st.st_mode) and stat.S_IMODE(st.st_mode)==0o600 and st.st_uid==os.getuid()
    with tempfile.TemporaryDirectory(dir=CHECK) as tmp:
        runtime = Path(tmp)
        os.link(H2_FIRST/'hld-new.tar.gz',CHECK/'hld-new.tar.gz')
        subprocess.run(['tar','-xzf',CHECK/'hld-new.tar.gz','-C',runtime,'kz','node'],check=True)
        assert sha(runtime/'kz/relay-h2.mjs')==sha(Path(__file__).with_name('relay-h2.mjs'))
        driver = Path(__file__).with_name('relay-long-stream.mjs')
        shutil.copy2(driver, runtime/'probe.mjs')
        key = keyfile.read_text().strip()
        assert key.startswith('sk-') and not any(c.isspace() for c in key)
        def run(job):
            work = CHECK/job
            work.mkdir(mode=0o700)
            budget = dict(CAMPAIGN_BUDGET_REQUIRED='1',CAMPAIGN_BUDGET_JOB=job,CAMPAIGN_BUDGET_ARM='acceptance',
                CAMPAIGN_BUDGET_TOKEN=budget_token,CAMPAIGN_BUDGET_URL=f'http://{proxy.HOST}:{service.server_port}')
            proxy_url = f'http://{proxy.HOST}:{network.server_port}'
            command = ['docker','run','--pull=never','--rm','-i','--read-only','--network','bridge',
                '--user',f'{os.getuid()}:{os.getgid()}','-e','HTTPS_PROXY='+proxy_url,'-e','HTTP_PROXY='+proxy_url,
                '-e','NO_PROXY=localhost,127.0.0.1,::1,10.123.0.1',
                '--mount',f'type=bind,source={runtime},destination=/runtime,readonly',
                '--mount',f'type=bind,source={work},destination=/probe-result',
                '--entrypoint','/runtime/node/bin/node',IMAGE,'--use-env-proxy','--import',
                '/runtime/kz/relay-tls-groups.mjs','/runtime/probe.mjs']
            proc = subprocess.run(command,input=json.dumps(dict(key=key,budget=budget)),capture_output=True,text=True,timeout=1150)
            if proc.returncode:
                safe = proc.stderr.replace(key,'[redacted]').replace(budget_token,'[redacted]')
                (work/'error.txt').write_text(safe[-4500:])
                raise RuntimeError(f'{job}: acceptance failed ({proc.returncode})')
            result = read(work/'verified.json')
            events = [json.loads(l) for l in (work/'provider-events.jsonl').read_text().splitlines()]
            requests = [e for e in events if e['event']=='request']
            assert len(requests)==3 and all(e['attempt']==0 for e in requests)
            assert len([e for e in events if e['event']=='response' and e['status']==200 and e['complete']])==3
            assert len([e for e in events if e['event']=='settlement_accepted'])==3
            wire = [json.loads(l) for l in (work/'relay-wire.jsonl').read_text().splitlines()]
            assert {e['alpn'] for e in wire if e['event']=='connected'}=={'h2'}, wire
            assert [e['status'] for e in wire if e['event']=='headers']==[200]*3
            with ledger.db() as db:
                for req,exchange in zip(requests,result['exchanges'],strict=True):
                    assert db.execute('SELECT state,actual FROM calls WHERE id=? AND job=?',
                        (req['lease'],job)).fetchone()==('settled',exchange['cost'])
            print(job,'3/3 settled',flush=True)
            return result
        try:
            single = run(jobs[0])
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                eight = list(pool.map(run,jobs[1:]))
            first = [r['exchanges'][0] for r in eight]
            assert max(e['start'] for e in first)<min(e['end'] for e in first), 'eight physical requests did not overlap'
            assert any(r['matchedToolResult'] for r in eight)
            status = ledger.status()
            assert not status['halt_reason'] and status['reserved_microcny']==status['uncertain_microcny']==0
            with ledger.db() as db:
                assert db.execute('SELECT state,count(*) FROM calls GROUP BY state').fetchall()==[('settled',27)]
            write(CHECK/'passed.json',dict(passed=True,real=True,physical=27,concurrency=8,rounds=3,
                mss=actual_mss,proxy_sha256=sha(CHECK/'model_proxy.py'),handler_sha256=sha(PREVIOUS/'dependencies/network_proxy.py'),
                runtime_sha256=sha(CHECK/'hld-new.tar.gz'),parent_runtime_sha256=pins['hld-new.tar.gz'],
                driver_sha256=sha(driver),spending=status,earlier_probe_spending=earlier,
                jobs=jobs,known_tokens=sum(u['totalTokens'] for r in [single]+eight for u in r['usages'])))
        finally:
            network.shutdown()
            network.server_close()
            service.shutdown()
            service.server_close()


def stage():
    gate = read(CHECK/'passed.json')
    assert gate['passed'] and gate['real'] and (gate['physical'],gate['concurrency'])==(27,8)
    assert gate['proxy_sha256']==sha(CHECK/'model_proxy.py') and (CHECK/'model_proxy.py').read_text()==patched_proxy()
    assert not NEW.exists()
    pins = seal_check(PREVIOUS)
    assert pins['hld-new.tar.gz']==gate['parent_runtime_sha256'] and sha(CHECK/'hld-new.tar.gz')==gate['runtime_sha256']
    assert sha(PREVIOUS/'dependencies/network_proxy.py')==gate['handler_sha256']
    original, retry = [read(root/'health.json') for root in (ORIGINAL,PREVIOUS)]
    assert all(h['state']=='finished' and not h['active'] for h in (original,retry))
    passed = {r['task'] for h in (original,retry) for r in h['rows'] if r['result']['reward']==1}
    assert passed=={'constraints-scheduling','headless-terminal'}
    failures = [r for r in retry['rows'] if r['task'] not in passed]
    tasks = [r['task'] for r in failures]
    assert len(set(tasks))==len(tasks)==8 and all(r['state']=='engineering_failure' for r in failures)
    rows = [dict(task=r['task'],arm=r['arm'],stage='first',job=r['job'].removesuffix('-tls-retry1')+'-mss-retry2',state='pending') for r in failures]
    # Conservative shared headroom including both older ledgers and the real probe.
    available = original['spending']['limit_microcny']
    for spend in (original['spending'],retry['spending'],gate['spending'],*gate['earlier_probe_spending']):
        available -= sum(spend[key] for key in ('settled_microcny','uncertain_microcny','reserved_microcny'))
    limit = min(available,160_000_000)
    assert limit>0
    root = Path(tempfile.mkdtemp(prefix='.tb2-evidence-eight-mss-',dir=HOME))
    for file in pins:
        if file.endswith('.tar.gz'):
            os.link((CHECK if file=='hld-new.tar.gz' else PREVIOUS)/file,root/file)
        else:
            shutil.copy2(PREVIOUS/file,root/file)
    for name in ('dependencies','image-cache','dependency-cache','venv'):
        (root/name).symlink_to((PREVIOUS/name).resolve(),target_is_directory=True)
    shutil.copytree(PREVIOUS/'environment-locks',root/'environment-locks')
    shutil.copytree(PREVIOUS/'smoke',root/'smoke')
    shutil.copy2(CHECK/'model_proxy.py',root/'model_proxy.py')
    def change(name,value):
        (root/name).write_text(json.dumps(value,indent=2)+'\n')
    definitions = read(root/'tasks.json')
    definitions['tasks'] = [d for d in definitions['tasks'] if d['name'] in tasks]
    assert [d['name'] for d in definitions['tasks']]==tasks
    change('tasks.json',definitions)
    change('claimed-pending.json',dict(rows=rows))
    budget = read(root/'budget-profile.json')
    assert (budget['model'],budget['max_output_tokens'],budget['requests_per_task'],budget['tools_per_task'],
            budget['task_limit_microcny'],budget['solver_seconds'])==('deepseek-flash',16384,400,600,20_000_000,7200)
    budget.update(jobs=[r['job'] for r in rows],campaign_limit_microcny=limit)
    change('budget-profile.json',budget)
    experiment = read(root/'experiment.json')
    assert experiment['concurrency']==8
    experiment.update(task_count=8,trial_count=8,campaign_cny=limit/1e6)
    change('experiment.json',experiment)
    protocol = read(root/'protocol.json')
    protocol.update(selection=tasks,total_trials=8,max_trials_with_retry=8,experiment=experiment,
                    replaces_engineering_failures_from=str(PREVIOUS),relay_tcp_maxseg=MSS)
    protocol['budget']['campaign_cny']=limit/1e6
    change('protocol.json',protocol)
    (root/'experiment.py').write_text(f"""import json
def validate_protocol(root):
    read=lambda name: json.loads((root/name).read_text())
    assert read('experiment.json')==read('protocol.json')['experiment']=={experiment!r}
    assert [r['name'] for r in read('tasks.json')['tasks']]=={tasks!r}
    assert read('claimed-pending.json')['rows']=={rows!r}
""")
    p = root/'campaign.py'
    code = replace(p.read_text(),'PORT=33914','PORT=33915')
    code = replace(code,'port=55914','port=55915')
    p.write_text(replace(code,'total_trials=9,retry_batches=0','total_trials=8,retry_batches=0'))
    change('ready.json',dict(passed=True,files={name:sha(root/name) for name in pins}))
    subprocess.run([root/'venv/bin/python','-B',p],cwd=root,check=True)
    write(root/'validation.json',dict(passed=True,gate=gate,selected=tasks,preserved=sorted(passed),
          remaining_after_previous_and_probe_microcny=available))
    root.rename(NEW)
    print(NEW, flush=True)


if __name__ == '__main__':
    with (HOME/'.tb2-evidence-extra10-h2-stream.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        {'check':run_gate,'stage':stage}[sys.argv[1]]()
