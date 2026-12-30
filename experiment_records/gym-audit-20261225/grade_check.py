"""Read-only aggregate audit for gym-fork20. Run via SSH from the campaign directory on research-host.invalid. CSV stdout only."""
from progress import B, read, get, sha
import sys, csv
p=read(B/'design.json')
assert p['id']=='036bf6fe566f69ef80c3bd8eb50a98d996d64d7c5af1a21c23945ab965fb462b'
pts={x['id']:x for x in p['points']}
table={};seen=set()
for k,n,a in p['jobs']:
    pt=pts[k]
    t=pt['task']
    d=sorted((B/'runs'/k/str(n)/a).glob('attempt-*'))[-1]
    r=get(d/'official.json')
    if not r: continue
    s=d/'scratch'
    grade=read(s/'grader.json')
    f=s/'report.json'
    report=read(f)[t.lower()]
    patch=(s/'model.patch').read_bytes()
    prior=read(B/'priors'/t/'audit/official.json')
    before=read(B/'priors'/t/'scratch/report.json')[t.lower()]['tests_status']
    after=report['tests_status']
    sol=read(d/'solved.json')
    g=grade['run']
    assert g not in seen and g==r['grade_id']
    seen.add(g)
    assert grade['verified'] and not grade['diagnostic'] and not grade['issues'] and grade['task']==t.lower()
    assert pt['initial_sha']==prior['public_state']==r['public_state'] and r['image_id']==prior['image_id']==pt['image'] and r['environment']==prior['environment']
    assert r['patch_sha256']==sha(patch) and r['report_sha256']==sha(f.read_bytes())
    assert report['resolved']==grade['reported_resolved']==bool(r['score'])
    assert r['plan']==p['id'] and r['repeat']==n and r['arm']==a and r['id']=='swegym:'+t and r['point']==pt['id']
    assert report['patch_successfully_applied'] is True
    P,F='PASS_TO_PASS','FAIL_TO_PASS'
    for m in P,F:
        assert set(before[m]['success']+before[m]['failure'])==set(after[m]['success']+after[m]['failure'])
        assert [len(after[m][c])for c in ('success','failure')]==r['tests'][m]
        assert [len(before[m][c])for c in ('success','failure')]==prior['tests'][m]
    assert not prior['score'] and prior['tests'][F][1]>0
    f1,f0=r['tests'][F]
    p1,p0=r['tests'][P]
    pf=set(before[P]['failure'])
    af=set(after[P]['failure'])
    assert bool(r['score'])==(f0==0 and p0==0)
    table[t,n,a]=dict(task=t,repeat=n,arm=a,attempt=r['attempt'],official=r['score'],turns=sol['turns'],
      limit=sol['limit']or'',tokens=sol['tokens'],patch_bytes=len(patch),verified=1,applied=1,
      target_pass=f1,target_fail=f0,original_compat_fail=len(pf),compat_pass=p1,compat_fail=p0,
      new_compat_fail=len(af-pf),persistent_compat_fail=len(af&pf),
      target_passed_with_only_preexisting_failures=int(not f0 and p0>0 and not(af-pf)),
      source=str(d.relative_to(B)))
for (task,n,a),r in table.items():
    r['triple']=int(all((task,n,arm) in table for arm in p['arms']))
w=csv.DictWriter(sys.stdout,fieldnames=list(next(iter(table.values()))),lineterminator='\n')
w.writeheader()
w.writerows(table.values())
