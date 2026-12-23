"""Rebuild decision points from failed SWE-Verified attempts only. No paid calls."""
import concurrent.futures as futures
import fcntl, json, re, shutil
from collections import Counter
from wire import ROOT, now, sha, serial, read, save, log
import roll_points as rp
import roll_seal as seal
from roll_seal import ITEMS, require, prefix_rows, reconstruct, Fork, verified_grade
from roll_formal import PILOT, B as OLD

B=ROOT/'rollout-failed10-20261222'
# Ordered by task; multiple candidates within a task are fallbacks only.
# Each signature is an observed public tool result. Grader results are never sent to a branch.
CASES=[
 (0,4661,1,'regression','Pylint home lookup still fails its assertion after the configuration edit.',
    [(5,'pylint/config','PYLINT_HOME'),(9,'unittest_lint','FAILED .*test_pylint_home.*AssertionError')]),
 (2,7324,1,'regression','Changing expression compilation still leaves the False identifier failing the matcher test.',
    [(14,'test_mark_expression','FAILED .*test_valid_idents.*False'),(19,'expression.py','ast'),(20,'test_mark_expression','FAILED .*test_valid_idents.*False')]),
 (4,7205,1,'regression','New bytes example passes but two runs of the fixture rendering tests fail on nine cases.',
    [(12,'setup-show','1 passed'),(13,'test_setuponly','9 failed, 16 passed'),(17,'test_setuponly','9 failed, 16 passed')]),
 (2,7205,2,'regression','Repr change passes the small bytes example but breaks nine fixture rendering tests.',
    [(3,'setuponly.py','saferepr'),(4,'setup-show','1 passed'),(5,'test_setuponly','9 failed, 16 passed')]),
 (0,7080,1,'regression','A previously passing module expansion test now rejects the path exclusion change.',
    [(52,'test_expand_modules','5 passed'),(56,'expand_modules.py',''),(57,'unittest_expand_modules','FAILED .*test_expand_modules_with_ignore')]),
 (0,4687,1,'regression','Two implementations of where still drop attributes from the result.',
    [(22,'computation.py','insertion'),(23,'xr.where',r'where: \{\}'),(30,'computation.py',r'\{\}')]),
 (0,4687,1,'regression','The override edit still loses attributes on both array and dataset reproductions.',
    [(22,'computation.py','insertion'),(23,'xr.where',r'where: \{\}.*ds where: \{\}')]),
 (2,6599,1,'repeated_failure','Three probes including two offset units reproduce incompatible timedelta and datetime subtraction.',
    [(13,'timedelta64','ResolutionError.*subtract'),(15,'datetime_to_numeric','ResolutionError.*subtract'),(21,'datetime_to_numeric','ResolutionError.*subtract')]),
 (0,7229,1,'repeated_failure','Two executions eleven steps apart reproduce a time coordinate incorrectly inheriting air temperature units.',
    [(2,'xr.where','result time attrs: .*degK'),(13,'xr.where','time attrs: .*degK')]),
 (2,20438,1,'regression','The edited symbolic set comparison still raises three exceptions under the native test runner.',
    [(64,'comparison.py','ProductSet'),(67,'sympy.test','is_Symbol.*3 exceptions')]),
]
def origin(d):
    task=d.parent.name
    source=d.parent.parent.relative_to(ROOT).as_posix()
    require(source in rp.SOURCES and task in ITEMS and d.resolve()==d,'unexpected source')
    item=ITEMS[task]
    g=read(d/'official.json')
    require(g['status']=='graded' and type(g['score']) is int and g['score']==0,'original not graded zero')
    require(not any((d/n).exists() for n in ('failed.json','grade-error.json')),'engineering failure')
    s=read(d/'solved.json')
    require(s['status']=='Submitted' and g.get('submitted') is True and s['patch_bytes']>0,'no submitted fix')
    require(task!='psf__requests-1921','network dependent')
    patch=(d/'submission.diff').read_bytes()
    require(len(patch)==s['patch_bytes'] and sha(patch)==s['patch_sha']==g['patch_sha256'],'submission drift')
    owner=read(ROOT/('plan.json' if source.startswith('runs/') else 'fourtemp-20261221/design.json'))['id']
    require(s['plan']==g['run']==owner and g['arm']==s['arm']==source.split('/')[-1],'attempt mismatch')
    require(task==s['task']==g['task'] and item['commit']==s['commit']==g['commit']
            and item['image_id']==s['image']==g['image_id'] and s['goal_sha']==sha(item['goal'].encode()),'identity drift')
    require(g['tests']['FAIL_TO_PASS'][1]>0 and g['report_sha256'],'no failed target test')
    evaluation,=(d/'grades').glob('*/evaluation-'+g['grade_id']+'.json')
    report=read(evaluation)
    require(all(report[k]==g[k] for k in ('task','grade_id','commit','image_id','tests','patch_sha256',
                                          'status','score','report_sha256')),'report drift')
    return dict(task=task,score=0,tests=g['tests'],plan=owner,grade_id=g['grade_id'],patch=g['patch_sha256'],
                attempts_path=str(d.relative_to(ROOT)),turns=s['turns'],proof={str(f.relative_to(d)):sha(f.read_bytes())
                for f in [d/'official.json',evaluation,d/'events.jsonl',d/'solved.json']})

def candidate(case):
    i,suffix,n,kind,reason,spec=case
    d,=(ROOT/rp.SOURCES[i]).glob('*-'+str(suffix)+'/attempt-%02d'%n)
    proof=origin(d)
    path=d/'events.jsonl'
    cut=spec[-1][0]
    rows={}
    for e,digest in rp._observations(path):
        rows[e['index']]=e
        if e['index']==cut:break
    require(cut in rows and proof['turns']>cut+1,'invalid decision boundary')
    for ix,cmd,signal in spec:
        r=rows[ix]
        require(cmd in r['command'] and re.search(signal,r['output'],re.S),f'missing evidence {ix}')
        require(r['returncode'] in (0,1) and not rp.ENV.search(r['output'][-1500:]),f'infra signal {ix}')
    point=dict(task=d.parent.name,source=str(path.relative_to(ROOT)),cut=cut,tools=len(rows),kind=kind,reason=reason,
               evidence=[t[0] for t in spec],prefix_sha256=digest)
    return point,proof

def validate(p):
    d=B/'points'/p['id']
    q=read(d/'ready.json')
    require(all(p[k]==v for k,v in q.items() if k not in ('kind','reason','evidence','pre_score')),'sealed point drift')
    require(q['pre_score'] in (None,0) and p['pre_score']==0,'missing starting score')
    g=read(d/'prior.json')
    item=ITEMS[p['task']]
    require(g['task']==p['task'] and g['commit']==p['commit']==item['commit'] and g['image_id']==p['base_image']==item['image_id']
            and g['patch_sha256']==p['patch']==sha((d/'base.diff').read_bytes()) and g['status']=='graded'
            and type(g['score']) is int and g['score']==0 and g['tests']['FAIL_TO_PASS'][1]>0,'starting state not confirmed failing')
    require(p['kind']!='regression' or (d/'base.diff').stat().st_size>0,'no edit')
    require(sha((d/'prefix.json').read_bytes())==p['prefix_hash'] and sha((d/'tmp.tar').read_bytes())==p['tmp'],'prefix changed')
    hist=reconstruct(item,p,prefix_rows(p))
    require(hist==read(d/'prefix.json')['history'] and sha(serial(hist))==p['history_hash'],'history mismatch')
    require(p['origin']==origin((ROOT/p['source']).parent),'origin changed')
    return p

def build(case):
    p,proof=candidate(case)
    pid=p['prefix_sha256'][:16]
    d=B/'points'/pid
    if pid in {r['id'] for r in read(OLD/'design.json')['points']}:
        d.mkdir(parents=True,exist_ok=True)
        for name in ('prefix.json','ready.json','tmp.tar','base.diff','prior.json'):
            src=PILOT/'points'/pid/name
            if not (d/name).exists():shutil.copyfile(src,d/name)
            require(sha(src.read_bytes())==sha((d/name).read_bytes()),'archive changed')
    s=seal.prepare(p)
    if not (d/'prior.json').exists():
        require(s['patch']==sha(b''),'non-empty patch without grade')
        save(d/'prior.json',verified_grade(ITEMS[p['task']],'',d/'prior'))
    with Fork(ITEMS[p['task']],s,d): pass
    return validate({**s,**p,'pre_score':0,'origin':proof,'pre_tests':read(d/'prior.json')['tests']})

def audit():
    old=read(OLD/'design.json')
    rows={}
    for source in rp.SOURCES:
        for f in sorted((ROOT/source).glob('*/attempt-*/events.jsonl')):
            d=f.parent
            record=dict(task=d.parent.name,score=read(d/'official.json').get('score') if (d/'official.json').exists() else None)
            try:record['eligible']=origin(d)
            except Exception as exc:record['excluded']=str(exc)[:140]
            rows[str(f.relative_to(ROOT))]=record
    archive=[dict(id=p['id'],source=p['source'],cut=p['cut'],**rows[p['source']]) for p in old['points']]
    save(B/'source-audit.json',dict(old=archive,attempts=rows))
    print('prior points',Counter(p['score'] for p in archive),'attempts',Counter(p.get('excluded','valid') for p in rows.values()),flush=True)

def main():
    B.mkdir(mode=0o700,exist_ok=True)
    lock=(B/'prepare.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    require(not (B/'design.json').exists(),'cohort frozen')
    seal.B=B
    rp.LIMIT=250
    audit()
    def inspect(case):
        try:
            s=build(case)
            row=dict(case=case,ok=True,point=s)
        except Exception as exc:
            row=dict(case=case,ok=False,error=f'{type(exc).__name__}: {str(exc)[:170]}')
        log(B/'preparation.jsonl',dict(at=now(),**row))
        print(now(),case[:3],case[-1][-1][0],row.get('error','accepted'),flush=True)
        return row
    with futures.ThreadPoolExecutor(3) as pool:results=list(pool.map(inspect,CASES))
    chosen={}
    for row in results:
        if row['ok']:chosen.setdefault(row['point']['task'],row['point'])
    save(B/'prepared.json',dict(cases=results,points=list(chosen.values()),script=sha((ROOT/'strict_points.py').read_bytes())))
    print('verified',list(chosen),flush=True)
if __name__=='__main__':main()
