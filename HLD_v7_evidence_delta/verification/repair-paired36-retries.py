"""Stage sealed replacements for specific paired36 engineering failures."""
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
HOME = Path('/mnt/sdb/home/lizh639')
BASE = HOME/'tb2-delta-recuris-paired36-relaycore-20261206'
RETRIES = {
    'solver': {
        ('build-pmars', 'recuris'),
        ('adaptive-rejection-sampler', 'recuris'),
        ('adaptive-rejection-sampler', 'hld-new'),
    },
    'verifier': {('pytorch-model-cli', arm) for arm in ('recuris', 'hld-new')},
    'late-harbor': {('caffe-cifar-10', 'recuris')},
}
GUARD = 'kz/provider-guard.mjs'


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_text(json.dumps(value, indent=2)+'\n')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def replace(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new, 1)


def guard(body):
    text = replace(body.decode(), 'let requestInit=init,jsonCorrections=0;',
                   'let requestInit=init,jsonCorrections=0,outputCapRecoveryUsed=false;')
    anchor = "      if(kind==='temporary'||!validation.complete) {"
    return replace(text, anchor, """      if(!outputCapRecoveryUsed && attempt+1<maxAttempts && !init?.signal?.aborted &&
          response.status===200 && validation.complete &&
          events.some(e=>e.type==='message_delta' && e.delta?.stop_reason==='max_tokens') &&
          events.some(e=>e.type==='content_block_start' && e.content_block?.type==='thinking') &&
          !events.some(e=>(e.type==='content_block_start' &&
            (e.content_block?.type==='tool_use' || e.content_block?.text?.trim())) ||
            (e.type==='content_block_delta' && e.delta?.type==='text_delta' && e.delta.text?.trim()))) {
        const body=JSON.parse(requestInit.body);
        const last=body.messages?.at(-1);
        if(body.tools?.length && last?.role==='user' &&
            (typeof last.content==='string' || Array.isArray(last.content))) {
          const hint={type:'text',text:'Continue from the messages above. Take one concrete native tool action now. Keep the response short.'};
          last.content=Array.isArray(last.content) ? [...last.content,hint] :
            [{type:'text',text:last.content},hint];
          const previous=checkpoint.id;
          requestInit={...requestInit,body:JSON.stringify(body)};
          checkpoint=checkpointRequest(directory,requestInit.body);
          outputCapRecoveryUsed=true;
          record({event:'reasoning_output_cap_recovery',lease,from_checkpoint_id:previous,
            checkpoint_id:checkpoint.id,tools_delivered:0});
          continue;
        }
      }
"""+anchor).encode()


def pack(source, target, old_hash):
    new_hash = None
    with tarfile.open(source, 'r|gz') as src, tarfile.open(str(target), 'w|gz', compresslevel=2) as out:
        for item in src:
            data = src.extractfile(item) if item.isfile() else None
            if item.name == GUARD:
                assert new_hash is None
                old = data.read()
                assert digest(old) == old_hash
                new = guard(old)
                new_hash = digest(new)
                item.size = len(new)
                data = io.BytesIO(new)
            out.addfile(item, data)
    assert new_hash
    return new_hash


VERIFIER_BOOTSTRAP = """
 if name=='pytorch-model-cli':
  system_bundle=ROOT/'pytorch-verifier-debs.tar'
  with system_bundle.open('rb') as stream:system_hash=hashlib.file_digest(stream,'sha256').hexdigest()
  if system_bundle.is_symlink() or system_hash!=PYTORCH_DEBS_SHA:raise VerifierInfrastructureError('System dependency archive drift')
  sys_target='/tmp/kz-verifier-debs.tar'
  await env.upload_file(system_bundle,sys_target)
  command += "\\n"+PYTORCH_INSTALL
"""
PYTORCH_INSTALL = r'''
set -eu
export DEBIAN_FRONTEND=noninteractive
test ! -L /tmp/kz-verifier-debs.tar
printf '%s  %s\n' PYTORCH_SHA /tmp/kz-verifier-debs.tar | sha256sum -c -
debs=$(mktemp -d /tmp/kz-verifier-debs.XXXXXX)
trap 'rm -rf "$debs"' EXIT
tar -xf /tmp/kz-verifier-debs.tar -C "$debs"
rm /tmp/kz-verifier-debs.tar
dpkg --unpack "$debs"/*.deb
dpkg --configure --pending
for package in curl ffmpeg libsm6 libxext6 libgl1; do
 test "$(dpkg-query -W -f='${Status}' "$package")" = 'install ok installed'
done
ldconfig -p | grep -F 'libGL.so.1'
cat > /opt/kz-verifier/shims/apt-get <<'EOF'
#!/bin/sh
case "$*" in
 update) exit 0 ;;
 'install -y curl ffmpeg libsm6 libxext6')
  for package in curl ffmpeg libsm6 libxext6 libgl1; do
   test "$(dpkg-query -W -f='${Status}' "$package")" = 'install ok installed' || exit 1
  done
  exit 0 ;;
esac
exec /usr/bin/apt-get "$@"
EOF
chmod 755 /opt/kz-verifier/shims/apt-get
'''


def stage_verifier(root, archive):
    with tarfile.open(archive) as bundle:
        names = bundle.getnames()
        assert len(names) > 10 and len(names) == len(set(names))
        assert all(Path(n).name == n and n.endswith('.deb') for n in names)
        assert all(bundle.getmember(n).isfile() for n in names)
        assert all(any(n.startswith(package+'_') for n in names) for package in ('ffmpeg','libgl1','libxext6','libsm6'))
    os.link(archive, root/'pytorch-verifier-debs.tar')
    value = sha(archive)
    source = root/'verifier_setup.py'
    text = replace(source.read_text(), 'class VerifierInfrastructureError',
                   f'PYTORCH_DEBS_SHA={value!r}\nPYTORCH_INSTALL={PYTORCH_INSTALL.replace("PYTORCH_SHA",value)!r}\nclass VerifierInfrastructureError')
    anchor = " result=await env.exec(command=command,user='root',timeout_sec=900)"
    source.write_text(replace(text, anchor, VERIFIER_BOOTSTRAP+anchor))
    return value


def offline(root):
    with tempfile.TemporaryDirectory(prefix='output-cap-', dir=root) as tmp:
        folder = Path(tmp)
        with tarfile.open(root/'hld-new.tar.gz','r:gz') as tar:
            files = ['node/bin/node', GUARD, 'kz/relay-recovery.mjs', 'kz/spending-client.mjs', 'kz/messages-protocol.mjs']
            for name in files:
                tar.extract(tar.getmember(name), folder, filter='data')
        test = folder/'kz/relay-output-cap-offline.mjs'
        shutil.copy2(HERE/test.name, test)
        report = subprocess.run([folder/'node/bin/node', '--test', test], cwd=folder,
                                timeout=30, capture_output=True, text=True)
        (root/'offline-verify.log').write_text(report.stdout+report.stderr)
        print(report.stdout+report.stderr, flush=True)
        report.check_returncode()


def stage(mode, archive=None):
    dest = BASE.with_name(BASE.name+'-engineering-'+mode)
    assert not dest.exists()
    wanted = RETRIES[mode]
    health = read(BASE/'health.json')
    rows = [r for r in health['rows'] if (r['task'], r['arm']) in wanted]
    assert len(rows) == len(wanted)
    assert all(r['state']=='engineering_failure' for r in rows)
    assert health['spending']['remaining_microcny']>=100_000_000
    selection = list(dict.fromkeys(r['task'] for r in rows))
    pins = read(BASE/'ready.json')['files']
    assert all(sha(BASE/name)==value for name,value in pins.items())
    root = Path(tempfile.mkdtemp(prefix='.tb2-paired36-engineering-'+mode+'-', dir=HOME))
    for name in pins.keys()-{'hld-new.tar.gz','recuris.tar.gz'}:
        if name.endswith('.tar.gz'):
            os.link(BASE/name, root/name)
        else:
            shutil.copy2(BASE/name, root/name)
    for name in ('dependencies','dependency-cache','image-cache','image-admissions','venv'):
        (root/name).symlink_to((BASE/name).resolve(), target_is_directory=True)
    shutil.copytree(BASE/'environment-locks', root/'environment-locks')
    shutil.copytree(BASE/'smoke', root/'smoke')
    protocol = read(BASE/'protocol.json')
    guard_hashes = {pack(BASE/name, root/name, protocol['shared_provider_guard_sha256'])
                    for name in ('hld-new.tar.gz','recuris.tar.gz')}
    assert len(guard_hashes)==1
    deps = stage_verifier(root, archive) if mode=='verifier' else None
    config = read(BASE/'tasks.json')
    config['tasks'] = [r for r in config['tasks'] if r['name'] in selection]
    assert [r['name'] for r in config['tasks']]==selection
    write(root/'tasks.json', config)
    queue = [dict(task=r['task'],arm=r['arm'],stage='first',job=r['job']+'-engineering1',state='pending') for r in rows]
    write(root/'claimed-pending.json', dict(rows=queue))
    budget = read(BASE/'budget-profile.json')
    assert budget['endpoint']=='https://api.relaycore.cn/v1/messages' and budget['model']=='deepseek-flash'
    limit = 20*len(queue)
    budget.update(jobs=[r['job'] for r in queue], campaign_limit_microcny=limit*1_000_000)
    write(root/'budget-profile.json', budget)
    experiment=read(BASE/'experiment.json')
    experiment.update(task_count=len(selection),trial_count=len(queue),campaign_cny=limit)
    write(root/'experiment.json', experiment)
    protocol['budget']['campaign_cny']=limit
    protocol.update(selection=selection,experiment=experiment,total_trials=len(queue),max_trials_with_retry=len(queue),
                    shared_provider_guard_sha256=next(iter(guard_hashes)),comparison='One authorized retry of each listed engineering failure',
                    source_campaign=str(BASE),recovered_attempts=[r['job'] for r in rows],
                    pytorch_verifier_debs_sha256=deps,model_request_concurrency=1)
    write(root/'protocol.json', protocol)
    (root/'experiment.py').write_text(f"""import json
def validate_protocol(root):
    read=lambda name: json.loads((root/name).read_bytes())
    assert read('experiment.json')==read('protocol.json')['experiment']=={experiment!r}
    assert [r['name'] for r in read('tasks.json')['tasks']]=={selection!r}
    assert read('claimed-pending.json')['rows']=={queue!r}
""")
    spending = root/'spending.py'
    spending.write_text(replace(spending.read_text(), """WHERE state='reserved'").fetchone()[0] >= 4:""",
                                """WHERE state='reserved'").fetchone()[0] >= 1:"""))
    port = {'solver': 33928, 'verifier': 33929, 'late-harbor': 33930}[mode]
    campaign=root/'campaign.py'
    code=replace(campaign.read_text(),'PORT=33919',f'PORT={port}')
    code=replace(code,'port=55919',f'port={port+22000}')
    campaign.write_text(replace(code,'total_trials=72,retry_batches=0',f'total_trials={len(queue)},retry_batches=0'))
    names = set(pins) | ({'pytorch-verifier-debs.tar'} if deps else set())
    write(root/'ready.json',dict(passed=True,files={n:sha(root/n) for n in sorted(names)}))
    offline(root)
    subprocess.run([root/'venv/bin/python','-B',campaign],cwd=root,check=True)
    write(root/'validation.json',dict(passed=True,offline_paid_calls=0,previous={r['job']:r['result']['trial'] for r in rows},
        archive_sha256={name:sha(root/name) for name in ('hld-new.tar.gz','recuris.tar.gz')},pytorch_verifier_debs_sha256=deps))
    shutil.copy2(Path(__file__),root/'deployment.py')
    root.rename(dest)
    print(dest,flush=True)
    subprocess.run([dest/'venv/bin/python','-B',dest/'dispatch.py','launch'],cwd=dest,check=True)


if __name__=='__main__':
    mode=sys.argv[1]
    assert mode in RETRIES and len(sys.argv)==(3 if mode=='verifier' else 2)
    with (HOME/'.tb2-paired36-engineering.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        stage(mode,Path(sys.argv[2]) if mode=='verifier' else None)
