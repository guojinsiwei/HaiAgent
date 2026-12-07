"""Stage the nine user-authorized retries with the verified TLS handshake fix."""
import argparse
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading

HOME = Path('/mnt/sdb/home/lizh639')
PARENT = HOME/'tb2-evidence-delta-relaycore-94a507f7cd4e-extra10-20261206'
ROOT = PARENT.with_name(PARENT.name+'-retry1')
VERSION = '94a507f7cd4e6ea54322295f643c2e439812cf600a853575c92d4f5c6575a4b6'
ENDPOINT = 'https://api.relaycore.cn/v1/messages'
IMAGE = 'sha256:05b0dbe6263ac544ba7d508ddc84807df19ce7417c6d4824869eb9a987e8e2f8'
TLS_DEFAULTS = """import tls from 'node:tls';
// Shorten ClientHello on the RelayCore path. Keep TLS version negotiation and verification.
tls.DEFAULT_ECDH_CURVE = 'X25519:P-256';
"""
PROBE = """const endpoint = 'https://api.relaycore.cn/v1/messages';
for (let wave = 0; wave < 3; wave++) {
  const results = await Promise.all(Array.from({length: 8}, async () => {
    const start = performance.now();
    try {
      const response = await fetch(endpoint, {
        method: 'HEAD', headers: {connection: 'close'}, signal: AbortSignal.timeout(12000),
      });
      return [response.status, Math.round(performance.now() - start)];
    } catch (error) {
      return [error.cause?.code ?? error.name, Math.round(performance.now() - start)];
    }
  }));
  console.log(JSON.stringify(results));
}
"""


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_text(json.dumps(value, indent=2)+'\n',encoding='utf-8')


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def replace_once(text, old, new):
    assert text.count(old)==1, old
    return text.replace(old,new,1)


def pack_runtime(stage):
    parent = PARENT/'hld-new.tar.gz'
    target = stage/'hld-new.tar.gz'
    module_path = 'kz/relay-tls-groups.mjs'
    entry_path = 'kz/container-run.mjs'
    patched = None
    with tarfile.open(parent,'r|gz') as source, tarfile.open(str(target),'w|gz',compresslevel=2) as destination:
        for item in source:
            assert item.name!=module_path
            if not item.isfile():
                destination.addfile(item)
                continue
            body = source.extractfile(item).read()
            if item.name==entry_path:
                assert patched is None
                original = "'--use-env-proxy','--import','/opt/kz/tb2-source-proof.mjs'"
                patched = replace_once(body.decode(),original,
                    "'--use-env-proxy','--import','/opt/kz/relay-tls-groups.mjs','--import','/opt/kz/tb2-source-proof.mjs'").encode()
                body = patched
            item.size = len(body)
            destination.addfile(item,io.BytesIO(body))
        assert patched is not None
        data = TLS_DEFAULTS.encode()
        item = tarfile.TarInfo(module_path)
        item.mode = 0o644
        item.size = len(data)
        destination.addfile(item,io.BytesIO(data))
    return {'entry_sha256':hashlib.sha256(patched).hexdigest(),'tls_module_sha256':hashlib.sha256(data).hexdigest(),
            'runtime_sha256':sha(target)}


def verify_proxy(stage, runtime):
    spec = importlib.util.spec_from_file_location('retry_network_proxy',stage/'dependencies/network_proxy.py')
    proxy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(proxy)
    sys.path.insert(0,str(stage))
    server = proxy.ThreadingHTTPServer((proxy.HOST,0),proxy.Handler)
    worker = threading.Thread(target=server.serve_forever,daemon=True)
    worker.start()
    try:
        with tempfile.TemporaryDirectory(prefix='tb2-relay-tls-probe-',dir=HOME) as work:
            work = Path(work)
            work.chmod(0o755)
            verify = {'node/bin/node':'node','kz/relay-tls-groups.mjs':'relay-tls-groups.mjs'}
            with tarfile.open(stage/'hld-new.tar.gz','r|gz') as tar:
                seen = set()
                for item in tar:
                    if item.name in verify:
                        path = work/verify[item.name]
                        path.write_bytes(tar.extractfile(item).read())
                        path.chmod(0o755 if path.name=='node' else 0o644)
                        seen.add(item.name)
                    if seen==set(verify):
                        break
            assert seen==set(verify)
            assert sha(work/'relay-tls-groups.mjs')==runtime['tls_module_sha256']
            proxy_url = f'http://{proxy.HOST}:{server.server_port}'
            out = subprocess.run([
                'docker','run','--pull=never','--rm','--network','bridge','--read-only',
                '--mount',f'type=bind,source={work},destination=/probe,readonly',
                '-e','HTTPS_PROXY='+proxy_url,'-e','HTTP_PROXY='+proxy_url,
                '-e','NO_PROXY=localhost,127.0.0.1,::1,10.123.0.1',
                '--entrypoint','/probe/node',IMAGE,'--use-env-proxy','--import','/probe/relay-tls-groups.mjs',
                '--input-type=module','-e',PROBE
            ],capture_output=True,text=True,check=True,timeout=52)
            waves = [json.loads(line) for line in out.stdout.splitlines()]
            print('KEYLESS_HEAD',json.dumps(waves),flush=True)
            assert len(waves)==3 and all(len(w)==8 and all(status==404 for status,_ in w) for w in waves)
            return waves
    finally:
        server.shutdown()
        server.server_close()
        sys.path.remove(str(stage))


def stage_campaign():
    assert not ROOT.exists(), ROOT
    original = read(PARENT/'health.json')
    assert original['state']=='finished' and not original['active']
    spending = original['spending']
    assert spending['reserved_microcny']==0
    assert spending['remaining_microcny']>=180_000_000
    completed, = [r for r in original['rows'] if r['task']=='headless-terminal']
    assert completed['result']['reward']==1
    selected = [r for r in original['rows'] if r is not completed]
    assert len(selected)==9 and all(r['state']=='engineering_failure' and r['result']['reward']==0
        and r['result']['provider']['kind']=='transport'
        and r['result']['provider']['reason']=='request_or_body_failed' for r in selected)
    assert all(r['result']['usage']['unknownUsageRequests']>=1 for r in selected)
    seal = read(PARENT/'ready.json')
    assert seal['passed'] and all(sha(PARENT/n)==v for n,v in seal['files'].items())
    stage = Path(tempfile.mkdtemp(prefix='.tb2-evidence-delta-extra10-tls-retry-',dir=HOME))
    for name in seal['files'].keys()-{'hld-new.tar.gz'}:
        shutil.copy2(PARENT/name,stage/name)
    for name in ('dependencies','image-cache','dependency-cache','venv'):
        (stage/name).symlink_to((PARENT/name).resolve(),target_is_directory=True)
    shutil.copytree(PARENT/'environment-locks',stage/'environment-locks')
    (stage/'smoke').mkdir()
    shutil.copy2(PARENT/'smoke/result.json',stage/'smoke/result.json')
    packed = pack_runtime(stage)
    tasks = [r['task'] for r in selected]
    rows = [dict(task=r['task'],arm=r['arm'],stage='first',job=r['job']+'-tls-retry1',state='pending') for r in selected]
    definitions = read(PARENT/'tasks.json')
    definitions['tasks'] = [d for d in definitions['tasks'] if d['name'] in tasks]
    assert [d['name'] for d in definitions['tasks']]==tasks
    write(stage/'tasks.json',definitions)
    write(stage/'claimed-pending.json',{'rows':rows})
    budget = read(PARENT/'budget-profile.json')
    assert (budget['endpoint'],budget['model'],budget['requests_per_task'],budget['tools_per_task'],
            budget['max_output_tokens'],budget['task_limit_microcny'],budget['solver_seconds'])==(
            ENDPOINT,'deepseek-flash',400,600,16384,20_000_000,7200)
    budget.update(campaign_limit_microcny=180_000_000,jobs=[r['job'] for r in rows])
    write(stage/'budget-profile.json',budget)
    experiment = read(PARENT/'experiment.json')
    assert experiment['concurrency']==8 and experiment['paid_attempts_per_arm_task']==1
    experiment.update(task_count=9,trial_count=9,campaign_cny=180)
    write(stage/'experiment.json',experiment)
    protocol = read(PARENT/'protocol.json')
    assert protocol['source_trees']=={'hld-new':VERSION}
    assert (protocol['endpoint'],protocol['model'],protocol['thinking'],protocol['temperature'])==(ENDPOINT,'deepseek-flash',False,0)
    protocol.update(selection=tasks,experiment=experiment,total_trials=9,max_trials_with_retry=9,
                    replaces_engineering_failures_from=str(PARENT),tls_key_exchange_groups=['X25519','P-256'])
    protocol['budget']['campaign_cny'] = 180
    write(stage/'protocol.json',protocol)
    (stage/'experiment.py').write_text(f"""import json
def validate_protocol(root):
    read=lambda name: json.loads((root/name).read_text())
    assert read('experiment.json')==read('protocol.json')['experiment']=={experiment!r}
    assert [r['name'] for r in read('tasks.json')['tasks']]=={tasks!r}
    assert read('claimed-pending.json')['rows']=={rows!r}
""")
    path = stage/'campaign.py'
    text = replace_once(path.read_text(),'PORT=33913','PORT=33914')
    text = replace_once(text,'port=55913','port=55914')
    path.write_text(replace_once(text,'total_trials=10,retry_batches=0','total_trials=9,retry_batches=0'))
    write(stage/'ready.json',{'passed':True,'files':{n:sha(stage/n) for n in seal['files']}})
    subprocess.run([stage/'venv/bin/python','-B',stage/'campaign.py'],cwd=stage,check=True)
    waves = verify_proxy(stage,packed)
    write(stage/'validation.json',dict(passed=True,source_tree=VERSION,endpoint=ENDPOINT,
        runtime=packed,proxy_synthetic_head=waves,source=str(PARENT),limits=experiment,
        original_remaining_microcny=spending['remaining_microcny'],
        original_uncertain_microcny=spending['uncertain_microcny'],
        preserved={'task':completed['task'],'reward':completed['result']['reward'],'trial':completed['result']['trial']},
        replacements=[{'task':r['task'],'original_attempt_id':r['attempt_id'],'trial':r['result']['trial']} for r in selected]))
    shutil.copy2(Path(__file__),stage/'deployment.py')
    stage.rename(ROOT)
    print(ROOT,flush=True)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    with (HOME/'.tb2-evidence-delta-extra10-tls-retry.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        stage_campaign()
