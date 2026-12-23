"""Read only local audit records. Use Python 3.10+."""
import csv, json, re, statistics
from collections import Counter, defaultdict
from pathlib import Path
from math import comb

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / 'semantic-audit-20261218' / 'refined'
SRC = HERE.parent / 'ee3-20261218'

def read(p):
    with p.open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))

def write(name, rows):
    with (HERE/name).open('w', encoding='utf-8-sig', newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

labels={x['id']:(int(x['discriminates']),x['contrast_reason']) for x in read(OLD/'pilot.csv')}
assert len(labels)==58
probe=json.loads((OLD/'probes.json').read_bytes())
tasks=set()
blind={}
for line in (HERE/'list.tsv').read_text(encoding='utf8').splitlines():
    i,t,ids,*test=line.split('\t')
    assert test==[probe[t][k] for k in ['a','b','test','insufficient']]
    tasks.add(t)
    for id in ids.split(','):
        assert id not in blind
        blind[id]=t
for name in 'abcd':
    for line in (HERE/(name+'.tsv')).read_text(encoding='utf8').splitlines():
        id,n,reason=line.split('\t')
        assert id in blind and id not in labels and int(n)>=0 and reason
        labels[id]=int(n),reason
assert set(blind)<=set(labels) and len(blind)==94
# A login banner seen during boot alone does not demonstrate a fresh post-boot connection.
labels.update({
    'a7cb5c23f':(15,'第8步在启动时收到登录提示，第15步引导完成后新建连接发送空回车，再次看到登录提示。'),
    'ce7358e0a':(12,'第7步首次登录提示，第12步引导完成后重连，空回车再次唤出提示。'),
})
seen=set()
results=[]
for x in read(SRC/'pairs.csv'):
    if x['benchmark']!='TB2.0' or x['baseline']!='recuris' or x['task'] not in tasks:
        continue
    a={k:x[k] for k in ('task','group','model','cny','pair')}
    for s,arm in [('D','D'),('B','R')]:
        id=x[s+'_id']
        assert id not in seen
        seen.add(id)
        n,reason=labels[id]
        record=json.loads((SRC/'blind'/x['group']/(id+'.json')).read_bytes())
        assert record['task']==x['task']==blind.get(id,x['task'])
        steps=record['steps']
        valid=[u['n'] for u in steps if not re.match('^Error: (?:invalid justification|sandbox escalation)',u['out'] or '',re.I)]
        assert len(set(valid))==len(valid) and (not n or n in valid) and valid
        pos=valid.index(n)+1 if n else 0
        a.update({arm+'_id':id,arm+'_actions':len(valid),arm+'_excluded':len(steps)-len(valid),
                  arm+'_n':n,arm+'_first':pos,arm+'_full':int(n>0),arm+'_12':int(0<pos<=12),
                  arm+'_official':int(x[s+'_official']),arm+'_why':reason})
    a['horizon']=min(a['D_actions'],a['R_actions'])
    for arm in 'DR':
        a[arm+'_matched']=int(0<a[arm+'_first']<=a['horizon'])
    results.append(a)
assert set(labels)==seen and len(results)==76 and len({(x['task'],x['model']) for x in results})==76
write('paired.csv',results)

def aggregate(data,group,m):
    v=lambda x,s:x[s+'_'+m]
    differences=[v(x,'D')-v(x,'R') for x in data]
    both=Counter(differences)
    n=both[1]+both[-1]
    p=min(1,2*sum(comb(n,j) for j in range(min(both[1],both[-1])+1))/2**n) if n else 1
    per_task=defaultdict(list)
    for x in data: per_task[x['task']].append((v(x,'D'),v(x,'R')))
    avgs=[statistics.mean(statistics.mean(t[i] for t in z) for z in per_task.values()) for i in range(2)]
    # Exact two-sided paired sign randomization, preserve dependence between observations of a task.
    dist=Counter({0:1})
    delta=0
    for z in per_task.values():
        score=sum(l-r for l,r in z)*(6//len(z))
        delta+=score
        next_dist=Counter()
        for val,freq in dist.items():
            next_dist[val+score]+=freq
            next_dist[val-score]+=freq
        dist=next_dist
    p_task=sum(freq for val,freq in dist.items() if abs(val)>=abs(delta))/sum(dist.values())
    return dict(group=group,measure=m,pairs=len(data),tasks=len(per_task),Delta=sum(v(x,'D') for x in data),
                Recuris=sum(v(x,'R') for x in data),D_only=both[1],R_only=both[-1],
                delta_pp=round(statistics.mean(differences)*100,2),paired_p=round(p,4) if len(data)==len(per_task) else '',
                task_D_pct=round(avgs[0]*100,2),task_R_pct=round(avgs[1]*100,2),
                task_delta_pp=round((avgs[0]-avgs[1])*100,2),task_p=round(p_task,4))

summary=[]
for key in ('gpt-6.2-sol','gpt-6.1-sol','deepseek-flash','extra','all'):
    group=[x for x in results if x['model']==key or key=='all' or (key=='extra' and x['group']=='tb')]
    print(key,'typical actions',*[statistics.median(x[s+'_actions'] for x in group) for s in 'DR'])
    for m in ('full','12','matched','official'):
        row=aggregate(group,key,m)
        summary.append(row)
        print(m,*[row[f] for f in ('Delta','Recuris','D_only','R_only','task_delta_pp','task_p')])
    for sign in [1,-1]:
        print('D only' if sign>0 else 'R only',dict(Counter(x['D_official']-x['R_official'] for x in group if x['D_full']-x['R_full']==sign)))
write('summary.csv',summary)
by_hit=[]
for d,r in ((1,0),(0,1),(1,1),(0,0)):
    selected=[x for x in results if (x['D_full'],x['R_full'])==(d,r)]
    official=Counter(x['D_official']-x['R_official'] for x in selected)
    by_hit.append(dict(D_hit=d,R_hit=r,pairs=len(selected),D_win=official[1],
                       tie=official[0],R_win=official[-1]))
write('coverage_vs_pass.csv',by_hit)
assert sum(x['D_win']-x['R_win'] for x in by_hit)==sum(x['D_official']-x['R_official'] for x in results)
