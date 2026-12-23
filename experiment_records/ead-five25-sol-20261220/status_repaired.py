"""Merge original scores, replacement attempts and terminal-state grading receipts, once per arm/task."""
from dispatch25 import *
R=H/'recovery-20261221'
m=read(H/'campaign.json');q=read(R/'campaign.json')
assert m['experiment']==q['experiment'] and q['original']==sha((H/'campaign.json').read_bytes())
assert len(m['schedule'])==len({(j['arm'],j['task']) for j in m['schedule']})==50
res=[]
fresh={j['prior']:j for j in q['schedule']}
gradeonly={j['id']for j in q['grade_only']}
counts=defaultdict(Counter);scores=defaultdict(dict);rr=defaultdict(list);errs=[];loop=[]
for j in m['schedule']:
 a,t=j['arm'],j['task'];orig=j['id'];new=fresh.get(orig)
 d=R/'runs'/new['id'] if new else H/'runs'/orig
 replacement=False
 if new and a=='delta_v4' and t=='tb21:chess-best-move':
    rid=sha(serial([new['id'],'chess-tls',1]))
    candidate=R/'runs'/rid
    if (candidate/'job.json').is_file():
        assert not (d/'audit/official.json').exists() and not (R/'cutoff'/d.name).exists()
        assert read(d/'outcome.json')['status']=='engineering' and events(d/'physical.jsonl')[-1]['error']=='unexplained output'
        assert read(candidate/'job.json')==read(R/'chess-tls/launch.json')['job']==dict(new,id=rid,supersedes=new['id'],retry_reason='chess-tls')
        replacement='chess-tls'
        d=candidate
 if new and a=='delta_v4' and t.startswith('swepro:instance_qutebrowser__qutebrowser-70248f'):
    rid=sha(serial([new['id'],'http400',1]))
    candidate=R/'runs'/rid
    if (candidate/'job.json').is_file():
        assert not (d/'audit/official.json').exists() and not (R/'cutoff'/d.name).exists()
        assert read(d/'outcome.json')['status']=='engineering' and events(d/'physical.jsonl')[-1]['http']==400
        assert read(candidate/'job.json')==read(R/'http400/launch.json')['job']==dict(new,id=rid,supersedes=new['id'],retry_reason='http400')
        replacement='retry400'
        d=candidate
 g=R/'regrade/official.json' if orig in gradeonly else d/'audit/official.json'
 st=read(d/'outcome.json')if(d/'outcome.json').exists()else {}
 rows=events(d/'physical.jsonl')
 done=[x for x in rows if x['event']!='start'];ok=[x for x in done if x['event']=='ok']
 if new:rr[a]+=done
 correction=R/'cutoff'/d.name
 origin='retry' if new else 'original'
 if replacement:origin=replacement
 if orig in gradeonly:origin='regrade'
 if (correction/'outcome.json').exists():
    assert new and st['status']=='engineering'and not g.exists()
    st=read(correction/'outcome.json');g=correction/'audit/official.json'
    assert st['id']==d.name and st['additional_requests']==0 and st['experiment']==m['experiment']
    origin='cutoff'
 if g.exists() and (orig in gradeonly or st):
    v=read(g);assert v['id']==t and v['score']in(0,1)
    if orig in gradeonly:
        receipt=read(R/'regrade/benchmark-receipt.json')
        assert receipt['job_id']==orig and receipt['score']==v['score'] and t=='tb21:query-optimize'
        st['environment']=sha(serial(next(row for row in m['plan']['rows'] if row['id']==t)))
    else:assert v['score']==st.get('score') and st['status']=='scored'
    cost=sum(x.get('tokens',0) for x in done)
    assert cost==st['tokens']
    scores[a][t]=(v['score'],cost,st.get('environment'),sum(bool(x.get('unknown'))for x in done))
    label='scored'
 elif orig in gradeonly:label='regrade' if not(R/'regrade/error.json').exists()else 'grade_error'
 elif (correction/'error.json').is_file():label='grade_error';errs.append((a,t[:44],'grade_error'))
 elif (correction/'source.json').is_file():label='grading'
 elif st:
    label=st['status'];errs.append((a,t[:40],st.get('error','')[:85],(done[-1].get('error','')if done else '')[:125]))
 elif not d.exists():label='waiting'
 elif (d/'solver-end.json').exists():label='grading'
 elif (d/'solver-start.json').exists():label='solving'
 else:label='init'
 if label in ('solving','init','grading'):loop.append((a,t[:38],label,len(ok),len(events(d/'audit/tools.jsonl')),ok[-1]['finished']if ok else None))
 counts[a][label]+=1
 res.append(dict(arm=a,task=t,status=label,source=origin,grade=str(g)if label=='scored'else None,
    score=scores[a].get(t,[None])[0],trial=d.name,known_tokens=sum(x.get('tokens',0)for x in done),unknown=sum(bool(x.get('unknown'))for x in done)))
print(now(),dict(counts))
for a in ['delta_v4','ead']:
 print(a,'pass',sum(x[0]for x in scores[a].values()),'of',len(scores[a]),'versions',Counter((x['returned'],x.get('version'),x.get('snapshot'),x.get('fingerprint'))for x in rr[a]if x['event']=='ok').most_common(5))
v,e=scores['delta_v4'],scores['ead']
both=sorted(v.keys()&e.keys());succ=[t for t in both if v[t][0] and e[t][0]]
for l in [both,succ]:
 print('pairs',len(l),'D,E',[(sum(z[t][0]for t in l),sum(z[t][1]for t in l),sum(z[t][3] for t in l))for z in (v,e)],'env mismatches',[t[:42] for t in l if v[t][2]!=e[t][2]])
for x in res:
 if x['source'] in ('cutoff','regrade') or x['status'] in ('engineering','grade_error','grading'):
    print(x['arm'],x['task'][:52],x['status'],x['source'],x['score'],x['known_tokens'],x['unknown'])
print('errors',errs)
if '--save' in sys.argv:save(R/'merged.json',dict(at=now(),experiment=m['experiment'],trials=res))

