"""One finite zero-inference Android transport revision, with fresh real preflight."""
import ast,hashlib,json,os,subprocess,sys,time
from pathlib import Path
R=Path(__file__).resolve().parent;B=R.parent/'opencua-baseline-516-20261026'
def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v):
    t=p.with_suffix('.tmp');t.write_text(json.dumps(v,indent=2));t.replace(p)
def alive(pid):
    try:return Path('/proc',str(pid),'stat').read_text().rsplit(')',1)[1].split()[0] not in {'Z','X'}
    except FileNotFoundError:return False
def main():
    probe=read(R/'mount-repair.json')['probe_pid'];deadline=time.monotonic()+3600
    while alive(probe):
        if time.monotonic()>deadline:raise RuntimeError('Original Android preflight still running; no mutation made')
        time.sleep(10)
    root=R/'environments/androidworld';original_probe=root/'preflight/androidworld/suz/androidworld-AudioRecorderRecordAudio'
    assert read(original_probe/'deployment.json')['status']=='preflight_passed','Mount repair preflight failed'
    assert read(original_probe/'runtime/runtime-preflight.json')['live_model_calls']==0
    assert not list((root/'runs').glob('androidworld/suz/*/cost-ledger.jsonl')) if (root/'runs').exists() else True
    gate=B/'repair2/androidworld-repair4-preflight/receipt.json';ready=B/'androidworld-repair4/ready-androidworld.json'
    g=read(gate);assert g['passed'] and g['model_calls']==0 and read(ready)['passed']
    checks=g['checks'];assert len(checks)==1 and checks[0]['task']=='androidworld-MarkorCreateNoteFromClipboard'
    assert checks[0]['passed'] and checks[0]['result']['status']=='preflight_passed'
    assert 0<=checks[0]['result']['result']['official_score']<=1
    source=B/'androidworld-repair4/harness/android_transport.py';target=root/'harness/android_transport.py'
    oldtext=target.read_text();newtext=source.read_text()
    assert oldtext.count('    return timeout')==1
    expected=oldtext.replace('    return timeout','    return max(float(timeout or 0),60)',1)
    assert ast.dump(ast.parse(expected),include_attributes=False)==ast.dump(ast.parse(newtext),include_attributes=False),'Unexpected transport changes'
    from release_gate import verify
    verify();oldlock=read(R/'release-lock.json');old_hash=sha(R/'release-lock.json')
    history=R/'deployment-history';history.mkdir(exist_ok=True)
    (history/(old_hash+'.release-lock.json')).write_bytes((R/'release-lock.json').read_bytes())
    (history/'android_transport-before-timeout.py').write_bytes(target.read_bytes())
    stop=R/'STOP';owned=False
    try:
        with stop.open('x') as f:f.write('Android transport revision; no worker interrupted\n')
        owned=True
        receipt=dict(time=time.time(),old_sha256=sha(target),new_sha256=sha(source),upstream_gate_sha256=sha(gate),
            upstream_ready_sha256=sha(ready),original_preflight=str(original_probe),live_model_calls=0)
        target.write_bytes(source.read_bytes())
        name=target.relative_to(R).as_posix();oldlock['files'][name]=sha(target)
        oldlock.update(revised_at=time.time(),revision_reason='Validated Android non-launch ADB deadline floor 60 seconds; no command replay')
        save(R/'release-lock.json',oldlock);new_hash=sha(R/'release-lock.json')
        for b in ['osworld','webarena_verified']:
            p=R/'gates'/(b+'.json');v=read(p);assert v['passed'] and v['release_sha256']==old_hash
            v.update(prior_release_sha256=old_hash,release_sha256=new_hash,runtime_unchanged=True,infrastructure_revision=oldlock['revision_reason']);save(p,v)
        oldgate=R/'gates/androidworld.json'
        if oldgate.exists():
            (history/'android-gate-before-timeout.json').write_bytes(oldgate.read_bytes());oldgate.unlink()
        receipt.update(release_sha256=new_hash);save(R/'android-transport-revision.json',receipt)
        verify()
    finally:
        if owned:stop.unlink()
    index=next(i for i,j in enumerate(read(R/'jobs.json')) if j['benchmark']=='androidworld' and j['task']=='androidworld-MarkorCreateNoteFromClipboard')
    python=B/'osworld-repair2/.venv/bin/python'
    subprocess.run([str(python),'-u',str(R/'run_job.py'),'--job',str(index),'--preflight'],check=True,cwd=R)
    receipt.update(passed=True,finished=time.time(),fresh_preflight_job=index);save(R/'android-transport-revision.json',receipt)
    print(json.dumps(receipt),flush=True)
if __name__=='__main__':main()
