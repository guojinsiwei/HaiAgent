"""Read-only live view. Run from the pilot root. No calls to the model or mutation of the study."""
from pathlib import Path
from collections import Counter,defaultdict
import json,time,subprocess

def read(path):
    try:return json.loads(path.read_bytes())
    except FileNotFoundError:return {}

def events(path):
    try:data=path.read_bytes()
    except FileNotFoundError:return []
    return [json.loads(line) for line in data.splitlines(keepends=True) if line.endswith(b'\n')]

def failure_reason(audit,stream):
    # Older attempts recorded the billing symptom as the stop reason.
    stop=read(audit/'provider-stop.json')
    if stop.get('kind')=='policy' or any(e.get('error_code')=='cyber_policy' for e in stream):
        return 'gpt_policy_refusal'
    if stop:return stop.get('reason')
    scratch=audit.parent/'scratch'
    issues=read(scratch/'grader.json').get('issues')
    if issues:return ','.join(issues)
    if any(r.get('patch_successfully_applied') is False for r in read(scratch/'report.json').values()):
        return 'official_patch_not_applied'

def dispatcher_alive(root,state):
    proc=Path('/proc')/str(state.get('pid',0))
    try:
        return (proc/'cwd').resolve()==root and any(arg in (b'delta2_evo.deployment.continue',
            b'run_expansion.py',b'handoff_expansion.py',b'stability_r4.py',b'stability_r41.py')
            for arg in (proc/'cmdline').read_bytes().split(b'\0'))
    except (FileNotFoundError,ProcessLookupError):return False

def main():
    root=Path.cwd()
    study=root/'study'
    state=read(root/'dispatch.json')
    print(time.strftime('%F %T %Z'),'dispatcher',state.get('pid'),dispatcher_alive(root,state),state.get('state'),'HOLD',(root/'HOLD').exists())
    cohort=read(root/'cohort-live.json')
    if cohort:print('handoff',cohort.get('pid'),dispatcher_alive(root,cohort),cohort.get('state'))
    pending=read(study/'pending.json')
    report=read(study/'report.json')
    print('study',report.get('status'),'past rounds',len(report.get('history',[])))
    grouped=defaultdict(Counter)
    ids=Counter()
    models=Counter()
    attempted=set()
    for base in sorted((study/'attempts').glob('*')):
        works=sorted(base.glob('*/job.json'),key=lambda p:p.stat().st_mtime_ns)
        for path in works:
            job=read(path)
            if not job:continue
            attempted.add(job['id'])
            audit=path.parent/'audit'
            committed=not audit.exists() and (study/'results'/base.name/'run.json').exists()
            if committed:audit=study/'results'/base.name
            running=path==works[-1] and (base/'in-flight').exists()
            score=read(audit/'official.json').get('score')
            stream=events(audit/'provider-events.jsonl')
            stop=failure_reason(audit,stream) if not committed else None
            label=('scored' if committed and type(score) is int and score in (0,1) else
                   'active' if running else 'old' if path!=works[-1] else
                   'policy' if stop=='gpt_policy_refusal' else 'review')
            req=[x for x in stream if x['event']=='request']
            paid=[x for x in stream if x['event']=='settlement_accepted']
            ident=[x for x in stream if x['event']=='llm_identity']
            for x in req:ids[x['endpoint'],x['peer'],x['requested_model']]+=1
            for x in ident:models[tuple(x.get(k) for k in ('returned_model','model_version','model_snapshot','system_fingerprint'))]+=1
            tokens=sum(x['tokens'] for x in paid)
            group=(job['round'],job['arm'][:9],job['benchmark'])
            row=grouped[group]
            row[label]+=1
            if label=='scored':row['passed']+=score
            row[label+'_tokens']+=tokens
            row['requests']+=len(req)
            row['settled']+=len(paid)
            row['retries']+=sum(bool(e.get('retryOf')) for e in req)
            row['unreconciled']+=sum(e['event']=='reconciliation_required' for e in stream)
            if label!='scored':
                age=round(time.time()-stream[-1]['time']) if stream else None
                print(*group,job['task'],path.parent.name[:8],label,stop or '-',len(req),len(paid),tokens,'age_s',age)
    for job in pending:
        if job['id'] not in attempted:
            grouped[job['round'],job['arm'][:9],job['benchmark']]['unstarted']+=1
    for key,row in grouped.items():print(*key,dict(row))
    print('ingress',dict(ids),'returned/version/snapshot/fingerprint',dict(models))
    for job in pending:
        if job['benchmark']=='swegym' and job['id'] not in attempted:
            tag='sweb.eval.x86_64.'+job['task'].split(':')[1].lower()+':latest'
            src='xingyaoww/'+tag.replace('__','_s_')
            r=subprocess.run(['docker','image','inspect','-f','{{.Id}}',src,tag],capture_output=True,text=True)
            images=r.stdout.strip().splitlines()
            print(job['task'],'ready' if r.returncode==0 and len(images)==2 and images[0]==images[1] else 'awaiting images')
if __name__=='__main__':main()
