"""Build the eight surf3 replacements from frozen runtime and scoring assets."""
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
BASE = Path('/mnt/data3/surf3/tb2-delta-recuris-paired36-relaycore-20261206-surf3')
DEST = BASE.with_name(BASE.name+'-tail-repair1')
TARGETS = {
    ('make-mips-interpreter','hld-new'), ('make-mips-interpreter','recuris'),
    ('gpt2-codegolf','hld-new'), ('regex-chess','hld-new'),
    ('llm-inference-batching-scheduler','hld-new'), ('sam-cell-seg','recuris'),
    ('mailman','hld-new'), ('mailman','recuris'),
}
GUARD = 'kz/provider-guard.mjs'


def read(p):
    return json.loads(p.read_bytes())


def write(p,data):
    p.write_text(json.dumps(data,indent=2)+'\n')


def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def replace(text,old,new):
    assert text.count(old)==1, old
    return text.replace(old,new,1)


def repair_guard(body):
    text=body.decode()
    start=text.index('          events.some(e=>e.type===\'content_block_start\' && e.content_block?.type===\'thinking\')')
    end=text.index("      if(kind==='temporary'||!validation.complete)",start)
    return (text[:start]+"""          !events.some(e=>e.type==='content_block_start' && e.content_block?.type==='tool_use')) {
        const body=JSON.parse(requestInit.body);
        const last=body.messages?.at(-1);
        if(last?.role==='user' && (typeof last.content==='string' || Array.isArray(last.content))) {
          const native=Boolean(body.tools?.length);
          const hint={type:'text',text:native
            ? 'Continue from the existing results. Take one small concrete native tool action now, or finish briefly if the task is complete.'
            : 'Complete the requested output in one compact response. Omit preamble and follow the requested output format.'};
          last.content=Array.isArray(last.content) ? [...last.content,hint] :
            [{type:'text',text:last.content},hint];
          const previous=checkpoint.id;
          requestInit={...requestInit,body:JSON.stringify(body)};
          checkpoint=checkpointRequest(directory,requestInit.body);
          outputCapRecoveryUsed=true;
          record({event:'output_cap_recovery',lease,from_checkpoint_id:previous,
            checkpoint_id:checkpoint.id,native_tools:native,tools_delivered:0});
          continue;
        }
      }
"""+text[end:]).encode()


def pack(source,out,expected):
    final=None
    with tarfile.open(source,'r|gz') as old,tarfile.open(str(out),'w|gz',compresslevel=2) as new:
        for item in old:
            stream=old.extractfile(item) if item.isfile() else None
            if item.name==GUARD:
                original=stream.read()
                assert final is None and hashlib.sha256(original).hexdigest()==expected
                updated=repair_guard(original)
                final=hashlib.sha256(updated).hexdigest()
                item.size=len(updated)
                stream=io.BytesIO(updated)
            new.addfile(item,stream)
    assert final
    return final


def offline(root):
    with tempfile.TemporaryDirectory(prefix='relay-test-',dir=root) as name:
        work=Path(name)
        files=['node/bin/node',GUARD,'kz/relay-recovery.mjs','kz/spending-client.mjs','kz/messages-protocol.mjs']
        with tarfile.open(root/'hld-new.tar.gz') as archive:
            for fn in files:
                archive.extract(archive.getmember(fn),work,filter='data')
        test=work/'kz/relay-tail-offline.mjs'
        shutil.copy2(HERE/test.name,test)
        check=subprocess.run([work/'node/bin/node','--test',test],capture_output=True,text=True,timeout=30)
        log=check.stdout+check.stderr
        (root/'output-recovery-offline.log').write_text(log)
        print(log,flush=True)
        check.check_returncode()


def stage():
    assert not DEST.exists()
    h=read(BASE/'health.json')
    pins=read(BASE/'ready.json')['files']
    assert all(sha(BASE/n)==value for n,value in pins.items())
    rows=[r for r in h['rows'] if (r['task'],r['arm']) in TARGETS]
    assert len(rows)==len(TARGETS) and all(r['state']=='engineering_failure' for r in rows)
    evidence={}
    for row in rows:
        result=row['result'];trial=Path(result['trial'])
        assert trial.is_relative_to(BASE)
        assert read(trial/'lifecycle.json')['stage']=='cleanup_succeeded'
        if row['task']=='mailman':
            err=read(trial/'result.json')['exception_info']
            assert err['exception_type']=='PermissionError' and 'verifier/ctrf.json' in err['exception_message']
            fault='verifier_report_permissions'
        else:
            log=(trial/'agent/live/dsh.jsonl').read_text().splitlines()
            events=[json.loads(line) for line in log[-20:]]
            assert any('max-tokens' in json.dumps(event.get('reason',{})) for event in events)
            fault='provider_max_tokens'
        evidence[row['job']]=dict(trial=str(trial),fault=fault)
    root=Path(tempfile.mkdtemp(prefix='.tb2-surf3-tail-',dir=BASE.parent))
    for name in pins.keys()-{'hld-new.tar.gz','recuris.tar.gz'}:
        os.link(BASE/name,root/name) if name.endswith('.tar.gz') else shutil.copy2(BASE/name,root/name)
    for name in ('venv','dependencies','dependency-cache','environment-locks','image-cache','image-admissions','smoke'):
        (root/name).symlink_to((BASE/name).resolve(),target_is_directory=True)
    protocol=read(BASE/'protocol.json')
    hashes={pack(BASE/(arm+'-retry.tar.gz'),root/(arm+'.tar.gz'),protocol['adaptive_rejection_sampler_retry_guard'])
            for arm in ('hld-new','recuris')}
    assert len(hashes)==1
    guard_hash=hashes.pop()
    life=root/'lifecycle_guard.py'
    life.write_text(replace(life.read_text(),'                validate_test_report(verifier)',"""                if verifier.task.paths.task_dir.name=='mailman':
                    command="test ! -L /logs/verifier/ctrf.json && test -f /logs/verifier/ctrf.json && chmod a+r -- /logs/verifier/ctrf.json"
                    access=await verifier.environment.exec(command=command,user='root',timeout_sec=15)
                    if access.return_code:
                        raise PermissionError('Unable to make the official Mailman report readable')
                validate_test_report(verifier)"""))
    cfg=read(BASE/'tasks.json')
    cfg['tasks']=[t for t in cfg['tasks'] if t['name'] in {r['task'] for r in rows}]
    tasks=[t['name'] for t in cfg['tasks']]
    queue=[dict(task=r['task'],arm=r['arm'],stage='first',job=r['job']+'-tailrepair1',state='pending') for r in rows]
    budget=read(BASE/'budget-profile.json');budget.update(jobs=[r['job'] for r in queue],campaign_limit_microcny=160_000_000)
    exp=read(BASE/'experiment.json');exp.update(task_count=len(tasks),trial_count=8,campaign_cny=160)
    protocol['budget']['campaign_cny']=160
    protocol.update(experiment=exp,selection=tasks,total_trials=8,max_trials_with_retry=8,
                    shared_provider_guard_sha256=guard_hash,model_request_concurrency=1)
    for name,body in [('tasks.json',cfg),('claimed-pending.json',dict(rows=queue)),('budget-profile.json',budget),
                      ('experiment.json',exp),('protocol.json',protocol),('original-failures.json',evidence)]:
        write(root/name,body)
    (root/'experiment.py').write_text(f"""import json
def validate_protocol(root):
    read=lambda name: json.loads((root/name).read_bytes())
    assert read('experiment.json')==read('protocol.json')['experiment']=={exp!r}
    assert [r['name'] for r in read('tasks.json')['tasks']]=={tasks!r}
    assert read('claimed-pending.json')['rows']=={queue!r}
""")
    spending=root/'spending.py'
    cap="(4 if (Path(__file__).parent/'SOURCE-DRAINED').is_file() else 2)"
    spending.write_text(replace(spending.read_text(),cap,'1'))
    f=root/'campaign.py'
    f.write_text(replace(replace(f.read_text(),'port=55919','port=55921'),
                         'total_trials=67,retry_batches=0','total_trials=8,retry_batches=0'))
    for filename in ('lifecycle_guard.py','campaign.py','spending.py','experiment.py'):
        compile((root/filename).read_bytes(),filename,'exec')
    write(root/'ready.json',dict(passed=True,files={n:sha(root/n) for n in [*pins,'original-failures.json']}))
    offline(root)
    subprocess.run([root/'venv/bin/python','-B',root/'campaign.py'],cwd=root,check=True,timeout=80)
    write(root/'validation.json',dict(passed=True,model_calls=0,guard_hash=guard_hash,previous=8))
    root.rename(DEST)
    print('Validated',DEST,flush=True)
    subprocess.run([DEST/'venv/bin/python','-B',DEST/'dispatch.py','launch'],cwd=DEST,check=True,timeout=110)


if __name__=='__main__':
    with (BASE/'.surf3-tail-repair.lock').open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        stage()
