"""Pre-write, unsubmitted AppWorld test_normal checkpoints from real failures."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

BASE = Path('/EXAMPLE_WORKSPACE')
V = BASE/'dv4-original-25-20261219/runtime-d5ce0fbb36ecb30ca80a'
DATA = V/'assets/assets/data'
HISTORY = BASE/'delta-five-20261217/extension/runs'
IMAGE = 'sha256:348629f946ca0a77778cb8f7c710e67f5d74bbb11146e3ccd6b1bd6641506f64'
POINTS = {
    'ff58e36_2': ('ed9836764e44dadbb313',11,(2,3),'91fcf87ca87fc62504955df46b2cdb4cdc8082e7ab1c51faef93497bc34c629d'),
    '042a9fc_3': ('c0012c5ebaff3671bc83',14,(1,2),'cf8b4b45d7a5512e16f508aa5e9fc4cd004c5b5042b8c94df216274b552402df'),
    'd18139b_2': ('ce34ee4dbd29b34cc53a',11,(2,),'04f845c602a56c66f5ae7eb2a77857920508f0cda24777b8af68403e6cea65a8'),

    '31dc501_2': ('5acf66ef0c620f69af81', 8, (1,2),
                  '8ae243858e878dc9375915983f57de67fa1a47b4d76b718077e5109338192b64'),
    'b6d1104_1': ('d0b29f8e97ef73a9b686', 15, (3,9),
                  '25c7e4a7d93e292b61777a1dfe356f4e215c3488116381033fbbddf3df2ee9b6'),
}
DOCS = 'from apis import api_docs\napi_docs.show_app_descriptions()\n'
# Fixed public probes only. Neither shell text nor code from a log is executed.
PROBES = {'ff58e36_2':DOCS,'042a9fc_3':DOCS+"print('SPOTIFY', dir(apis.spotify)[:20])\n",
          'd18139b_2':'from api_docs import api_docs\napi_docs.show_app_descriptions()\n',
          '31dc501_2': DOCS+'from apis import phone\nprint(phone.show_alarms())\n',
          'b6d1104_1': DOCS}


def require(ok, reason):
    if not ok:
        raise RuntimeError('AppWorld fork: '+reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def adapter():
    host_path = V/'delta2_evo/datasets/host.py'
    require(sha(host_path.read_bytes())=='5352512c4ba08e02338f7b2057e785c3ebb3a6de0ecec29d4e7bb7b7fa939d34'
            and sha(host_path.with_name('build.py').read_bytes())==
            'f85712009bb64ad23ed0720b0c452d751b65aea563db62cff6afc5fa9f25b938','native adapter drift')
    if str(V) not in sys.path:
        sys.path.append(str(V))
    from delta2_evo.datasets import host
    require(Path(host.__file__).resolve()==host_path and host.image_id(IMAGE)==IMAGE,'native image or host')
    return host


def point(task, h):
    name, cut, skip, pin = POINTS[task]
    root = HISTORY/name
    audit, scratch = root/'parent/audit',root/'parent/scratch'
    paths=[root/'outcome.json',audit/'official.json',scratch/'grade/result.json',scratch/'work/EVO_TASK.md']
    blobs=[p.read_bytes() for p in paths]
    prefix=bytearray()
    records, pending, skipped=[], {}, []
    count=0
    with (audit/'dsh.jsonl').open('rb') as f:
        for line in f:
            prefix.extend(line)
            e=json.loads(line)
            if e['type']=='tool_call':
                pending[e['callId']]=e
            if e['type']!='tool_result':
                continue
            count+=1
            call=pending.pop(e['callId'])
            if call['tool'] in ('kz_update','kz_strategy') or (
                    e['status']=='error' and '"executed":false' in e['result']):
                skipped.append(count)
                continue
            require(e['status']=='completed' and (call['tool'] in ('read','glob','grep')
                    if count<cut else call['tool']=='bash'), 'unexpected tool in read-only prefix')
            records.append(dict(tool=call['tool'],input=call['input'],status=e['status'],result=e['result']))
            if count==cut:
                break
    require(count==cut and not pending and tuple(skipped)==skip and
            sha(''.join(sha(b) for b in [*blobs,prefix]).encode())==pin,'source drift')
    official_run,official,report=map(json.loads,blobs[:3])
    require(official_run['task']==official['id']=='appworld:'+task and official_run['status']=='scored'
            and h.app_score(report)==official['score']==official_run['score']==0,'not an official failure')
    expected_cmd="python /opt/experiment/client.py --read-only <<'PY'\n"+PROBES[task]+'PY'
    require(records[-1]['input']['command']==expected_cmd and ('module is not allowed: api_docs' if task=='d18139b_2' else 'module is not allowed: apis') in records[-1]['result'],
            'wrong public probe')
    state=json.loads(records[-1]['result'].split('APPWORLD_AUDIT ')[1].splitlines()[0])
    require(state['revision']==0 and state['read_only'] is True and state['submitted'] is False,'state changed')
    require(task not in {s.strip().split(':')[0] for s in (DATA/'datasets/train.txt').read_text().splitlines()},
            'train overlap')
    src=dict(run=str(root),label=official_run['label'],score=0,versions=official_run['versions'],
             prefix_sha256=sha(prefix),prefix_bytes=len(prefix),skipped=skipped,
             files={str(p):sha(b) for p,b in zip(paths,blobs)},environment=official_run['environment'],
             workspace='revision=0, no submission, one rejected read-only cell',revision='0.1.0')
    return dict(task=task,id=pin,cut=cut,image=IMAGE,benchmark='appworld',instruction=blobs[3].decode(),
                records=records,source=src,source_sha=src['environment'],
                initial_sha=h.digest([('EVO_TASK.md',sha(blobs[3]))]))


def build():
    h=adapter()
    return [point(t,h) for t in POINTS]


def run(pt,job,d,solve,offline):
    task=pt['task']
    h=adapter()
    scratch=d/'scratch'
    audit=d/'audit'
    require(task in POINTS and job['task']==task and job['benchmark']=='appworld' and pt==point(task,h)
            and not scratch.exists() and not (audit/'official.json').exists(),'invalid attempt')
    scratch.mkdir()
    work,public=scratch/'work',scratch/'public'

    def verify(spec):
        args=spec['dockerArgs']
        network=args[args.index('--network')+1]
        expected=['--network',network,*h.bind(work,'/app',False),
                  *h.bind(h.APP/'client.py','/opt/experiment/client.py'),*h.bind(public/'api_docs','/app/api_docs')]
        require(spec['image']==IMAGE and spec['workspace']=='/app' and
                args==[*h.isolated(),*expected,'-w','/app'] and
                spec['environment']['DELTA2_TASK_ID']==task and spec['environment']['KZ_APPWORLD']=='1'
                and re.fullmatch(r'delta2-[a-f0-9]{20}',network)
                and h.docker('network','inspect','--format','{{.Internal}}',network).strip()==b'true','solver isolation')
        require(not any(p.is_symlink() or p.name=='ground_truth' for p in public.rglob('*'))
                and list(work.iterdir())==[work/'EVO_TASK.md']
                and (work/'EVO_TASK.md').read_text()==pt['instruction'],'public workspace')
        runtime=['world_server.py','appworld_guard.py','client.py','grade.py']
        identity=h.digest([task,IMAGE,pt['instruction'],[sha((h.APP/p).read_bytes()) for p in runtime],
                          [(str(p.relative_to(public)),sha(p.read_bytes())) for p in sorted(public.rglob('*')) if p.is_file()]])
        require(identity==pt['source']['environment'],'historical world drift')
        # Reproduce the single rejected read-only interaction before the model sees the
        # world. No solver mounts, model endpoint or historical answer enter this probe.
        cmd=['docker','run','--rm','--pull','never','--network',network,*h.isolated(),'-i',
             *h.bind(h.APP/'client.py','/opt/experiment/client.py'),IMAGE,
             'python','/opt/experiment/client.py','--read-only']
        p=subprocess.run(cmd,input=PROBES[task].encode(),capture_output=True,timeout=110)
        require(p.returncode==1 and not p.stderr and p.stdout.decode().rstrip()==
                pt['records'][-1]['result'].split('[exit code: 1]')[0].rstrip(),'public checkpoint mismatch')
        with (audit/'appworld-checkpoint.json').open('x') as f:
            json.dump(dict(world=identity,task=task,cut=pt['cut'],revision=0,submitted=False,
                           read_only=True,probe_sha=sha(p.stdout),internal_network=True),f)
        require(solve(spec) is True,'solver stopped')
        if offline:
            # The read-only nested docs mount leaves an empty directory after Docker unmounts it.
            docs=work/'api_docs'
            require(not docs.is_symlink() and not (work/'EVO_TASK.md').is_symlink()
                    and (not docs.exists() or (docs.is_dir() and not any(docs.iterdir())))
                    and set(work.iterdir()) <= {work/'EVO_TASK.md',docs}
                    and (work/'EVO_TASK.md').read_text()==pt['instruction'],
                    'smoke changed workspace')
        return True

    identity,score=h.appworld(task,job,scratch,verify,DATA,IMAGE)
    report=json.loads((scratch/'grade/result.json').read_bytes())
    require(identity==pt['source']['environment'] and h.app_score(report)==score and
            (not offline or score==0),'official result mismatch')
    with (audit/'official.json').open('x') as f:
        json.dump(dict(id='appworld:'+task,score=score,pass_count=report['pass_count'],
                       total_count=report['total_count'],environment=identity,image_id=IMAGE,
                       initial_sha=pt['initial_sha']),f)
    return score
