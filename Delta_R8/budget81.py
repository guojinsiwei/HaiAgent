"""Grade a preserved SWE-Gym tree on a clean copy, without reopening the solver."""
import fcntl,hashlib,os,shutil,subprocess,tempfile
from pathlib import Path
import engine
from engine import ROOT,read,save,check,digest,lines,host,launch,SOURCE
from run81 import PARENT,intact,key
from trace8 import trace

ID='1216518ab34e853ae5eb'
ATTEMPT='eefeaa5b0df8ad7498a8523c4a7c6622eb64ed54811005599ac0247d28c38829'
SRC=PARENT/'runs'/ID
DEST=ROOT/'mypy-grade'
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def tree(folder):
    files={}
    for p in folder.rglob('*'):
        k=str(p.relative_to(folder))
        if p.is_symlink(): files[k]=['link',os.readlink(p)]
        elif p.is_file(): files[k]=[p.stat().st_mode & 0o777,sha(p)]
        elif not p.is_dir(): raise ValueError('special file')
    return digest(files)

def check_budget(a,job):
    events=lines(next((a/'kz').glob('*.jsonl')))
    last=events[-1]
    check(last['event']=='budget_exhausted' and last['usage']['requests']==400
          and not (a/'provider-stop.json').exists(),'not a clean request-limit stop')
    p=read(a/'prefix-proof.json')
    check(p['verified'] and p['experiment']==job['experiment'] and
          p['origin']==job['policy']['r6']['origin'],'prefix mismatch')
    pin=read(a/'pair-identity.json')
    check(pin['policyId']==job['policyId'] and pin['source']==SOURCE,'policy')
    ev=lines(a/'provider-events.jsonl')
    req=[e for e in ev if e['event']=='request']
    settled=[e for e in ev if e['event']=='settlement_accepted']
    check(len(req)==len(settled)==400-job['prefix_requests'] and
        len(set(r['lease'] for r in req))==len(req) and
        {x['lease'] for x in req}=={x['lease'] for x in settled} and
        not any(x['event']=='reconciliation_required' for x in ev),'unsettled')
    return last['usage'],sum(e['tokens'] for e in settled)

def reconcile(a,job):
    usage,tokens=check_budget(a,job)
    if not (a/'pair-transport.json').exists():
        subprocess.run([str(ROOT/'assets/node/bin/node'),str(ROOT/'pair-check.mjs'),str(a),
            job['experiment'],job['task'],job['arm'],SOURCE],check=True,timeout=90)
    t=read(a/'pair-transport.json')
    check(t['ok'] and not t.get('unsettled') and t['tokens']==tokens and
          t['requests']+job['prefix_requests']==400,'transport')
    return t,usage

def checkpoint(a,work):
    journal,=(a/'kz').glob('*.jsonl')
    final=lines(journal)[-1]
    snap=read(journal.with_suffix('.json'))
    check(all(final[k]==snap[k] for k in ('session','hostSeq','commitSeq')),'uncommitted work')
    check(not snap['full']['backgroundJobs']['items'],'unverified background tasks')
    script="import {fingerprint} from './frozen_delta/workspace.mjs';console.log(await fingerprint(process.argv[1]))"
    fingerprint=subprocess.check_output([str(ROOT/'assets/node/bin/node'),'--input-type=module',
        '-e',script,str(work.resolve())],text=True,timeout=90).strip()
    check(fingerprint.startswith('sha256:') and fingerprint==snap['full']['scope'],'workspace changed')
    return fingerprint

def install():
    """Let the native host grade clean SWE-Gym request-limit stops only."""
    invoke=engine.invoke
    if getattr(invoke,'budget81',False):return
    def boundary(job,spec,audit,parent=None,test_gate=None):
        try:return invoke(job,spec,audit,parent,test_gate)
        except RuntimeError as err:
            if test_gate is not None or str(err)!='solver stopped 1' or job['benchmark']!='swegym':
                raise
            transport,usage=reconcile(audit,job)
            scope=checkpoint(audit,audit.parent/'scratch/work')
            save(audit/'budget-boundary.json',dict(end='budget_exhausted',scope=scope,
                 usage=usage,physical=transport['tokens'],experiment=job['experiment']))
            return True
    boundary.budget81=True
    engine.invoke=boundary

def verified_grade():
    raw,c,job=original()
    r=read(DEST/'verified.json')
    trial=DEST/r['folder']
    check(trial.resolve().parent==DEST and r['source_attempt']==ATTEMPT and
          r['experiment']==job['experiment'] and r['job']==ID and r['environment']==c['environment'],'wrong grade')
    s=trial/'scratch'; a=trial/'audit'
    check(sha(s/'report.json')==r['report_sha256'] and sha(s/'model.patch')==r['patch_sha256']
          and sha(a/'official.json')==r['official_sha256'] and read(s/'grader.json')['verified']
          and read(a/'official.json')==dict(id=job['task'],score=r['score'])
          and host.gym_score(c['row']['task'],read(s/'report.json'))==r['score'],'score drift')
    t,usage=reconcile(a,job)
    check(t['tokens']==raw['physical']==r['physical'] and r['tokens']==t['tokens']+job['prefix_tokens']
          and r['requests']==usage['requests']==400 and not r['added_requests'],'cost drift')
    check(tree(SRC/'child/scratch/work')==r['tree'],'stored work drift')
    r['scope']=checkpoint(SRC/'child/audit',SRC/'child/scratch/work')
    check(checkpoint(a,s/'work')==r['scope'],'copy drift')
    return r

def original():
    intact()
    raw=read(SRC/'outcome.json');c=read(SRC/'source.json')['case']
    check(digest(raw)==ATTEMPT and raw['status']=='error' and raw['reason']=='RuntimeError'
          and c['task']=='swegym:python__mypy-15355' and c['slot']=='control'
          and key(c)==ID and c in read(PARENT/'train-2-cases.json')['cases'],'incident mismatch')
    job=read(SRC/'child/job.json')
    check(job==engine.make(c['row'],'child',raw['experiment'],c['policy'],c['prefix']),'original job')
    check(raw['experiment']==digest([read(PARENT/'train-2-cases.json')['tag'],c['task'],c['policy']]),'experiment')
    return raw,c,job

def grade():
    os.umask(0o077)
    raw,c,job=original()
    orig=SRC/'child/scratch'
    check(not (SRC/'child/audit/official.json').exists(),'already graded at source')
    check(orig.resolve()==orig and (orig/'ref/index/refs/heads/master').read_text().strip()==
          '44eba36e068a3495e8504c50970468f7734d481c','wrong host baseline')
    if (DEST/'verified.json').exists():
        print('existing verification',read(DEST/'verified.json')['score']);return
    engine.setup()
    DEST.mkdir(exist_ok=True)
    trial=Path(tempfile.mkdtemp(dir=DEST,prefix='grade-'))
    print('grading',trial,flush=True)
    a=trial/'audit'
    shutil.copytree(SRC/'child/audit',a,symlinks=True)
    check(not (a/'pair-transport.json').exists(),'unexpected previous transport')
    t,usage=reconcile(a,job)
    check(t['tokens']==raw['physical'],'cost')
    events=lines(next((a/'kz').glob('*.jsonl')))
    feedback=trace(c['policy']['r6']['r7'],events)
    before=tree(orig/'work')
    scratch=trial/'scratch'
    def restore(spec):
        check(spec['image']==c['row']['image_id'] and spec['workspace']=='/testbed','wrong image')
        # Only ever move a new, disposable checkout inside the fresh grader tree.
        ref='ref/index/refs/heads/master'
        check((scratch/ref).read_bytes()==(orig/ref).read_bytes(),'baseline mismatch')
        check(sha(scratch/'work/EVO_TASK.md')==sha(orig/'work/EVO_TASK.md'),'task mismatch')
        (scratch/'work').rename(trial/'clean-checkout')
        shutil.copytree(orig/'work',scratch/'work',symlinks=True)
        check(tree(scratch/'work')==before,'copy mismatch')
        return True
    env=host.evaluate(job,a,scratch,restore,manifest=ROOT/'all.json',**launch.META)
    check(env==c['environment'] and tree(orig/'work')==before,'environment or source changed')
    meta=read(scratch/'grader.json')
    score=read(a/'official.json')
    check(meta['verified'] and not meta.get('issues') and score['id']==job['task']
          and score['score']==host.gym_score(c['row']['task'],read(scratch/'report.json')),'grade')
    result=dict(task=c['task'],job=ID,source_attempt=ATTEMPT,experiment=job['experiment'],
        status='scored',score=score['score'],environment=env,folder=trial.name,tree=before,
        patch_sha256=sha(scratch/'model.patch'),patch_bytes=(scratch/'model.patch').stat().st_size,
        official_sha256=sha(a/'official.json'),report_sha256=sha(scratch/'report.json'),
        end='budget_exhausted',requests=usage['requests'],tools=usage['tools'],versions=t['versions'],
        physical=t['tokens'],tokens=t['tokens']+job['prefix_tokens'],added_physical=0,added_requests=0,
        action='continue',**feedback)
    save(DEST/'verified.json',result)
    print('VERIFIED',score,result['tokens'],result['patch_bytes'],flush=True)

if __name__=='__main__':
    with open('grade.lock','a') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        grade()
