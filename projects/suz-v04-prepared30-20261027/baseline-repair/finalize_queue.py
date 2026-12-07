"""Freeze validated source and enqueue the authorized matched cohort."""
import hashlib,json,os,re,subprocess,time
from pathlib import Path
R=Path(__file__).resolve().parent;C=R.parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    log=(R/'offline-tests.log').read_text()
    assert '\nOK\n' in log and 'FAILED (' not in log,'Offline tests not passed'
    deployment=json.loads((R/'deployment-validation.json').read_text())
    assert deployment['passed'] and deployment['model_calls']==0
    original=json.loads((C/'jobs.json').read_text());assert len(original)==720
    assert len({r['budget_bucket'] for r in original})==720
    (R/'jobs.json').write_text(json.dumps(original,indent=2))
    # Pin actual executable source, task manifests/configs and immutable memory.
    files={}
    for p in R.rglob('*'):
        if not p.is_file() or p.is_symlink() or '__pycache__' in p.parts:continue
        relative=p.relative_to(R)
        if any(part in {'logs','runs','assets','preflight','preflights','method-ipc','embedding-cache'} for part in relative.parts):continue
        if p.suffix in {'.py','.json','.pkl'} and p.name not in {'release-lock.json','validation.json','queue-state.json','queue-status.json','queue-exited.json'}:
            files[str(relative)]=sha(p)
    (R/'release-lock.json').write_text(json.dumps(dict(created=time.time(),files=files,
        model='glm-5.3-flash',executor='pinned OpenCUA, matching current bare baseline',all_roles_metered=True),indent=2))
    (R/'validation.json').write_text(json.dumps(dict(passed=True,model_calls=0,tests=int(re.findall(r'Ran (\d+) tests',log)[-1]),
        log_sha256=sha(R/'offline-tests.log'),source_sha256=sha(R/'release-lock.json'),
        environment_gate='Each benchmark must pass real zero-model preflight before formal dispatch',time=time.time()),indent=2))
    (C/'status.json').write_text(json.dumps(dict(stage='opencua_revision_queued',
        legacy_dispatch_allowed=False,active_release=str(R),jobs=720,budget_cny=5760,
        wait_for_existing_bare_baseline=True),indent=2))
    from release_gate import verify
    verify()
    out=(R/'queue.log').open('a')
    proc=subprocess.Popen([str(C/'.venv/bin/python'),'-u',str(R/'dispatch.py')],cwd=R,
        stdin=subprocess.DEVNULL,stdout=out,stderr=out,start_new_session=True,
        env=dict(os.environ,CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1'))
    (R/'queue.pid').write_text(str(proc.pid))
    print(json.dumps(dict(pid=proc.pid,queued=720,budget_cny=5760,per_task_cny=8,legacy_held=True)))
if __name__=='__main__':main()
