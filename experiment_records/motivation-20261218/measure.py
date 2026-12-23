"""Reproduce the descriptive audit from archived, paired observations. No agent calls."""
import csv
import json
from pathlib import Path
from statistics import mean, median
from collections import defaultdict

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "ee3-20261218"
def read(p):
    return json.loads(p.read_bytes())

def save(name, rows):
    with (HERE/name).open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

with (SRC/'pairs.csv').open(encoding='utf-8-sig', newline='') as f:
    pairs = [r for r in csv.DictReader(f) if r['baseline']=='recuris']
tb = [r for r in pairs if r['benchmark']=='TB2.0']
swe = [r for r in pairs if r['benchmark']=='SWE-Verified']
assert len(tb)==135 and len(swe)==55
assert len(set(x["pair"] for x in tb+swe))==190
div = [r for r in tb if r['D_official']!=r['B_official']]
nn = [r for r in div if r['D_status']==r['B_status']=='N']
def tb_counts(rows):
    return dict(n=len(rows),tasks=len(set(r['task'] for r in rows)),
                delta_pass=sum(int(r['D_official']) for r in rows),
                recuris_pass=sum(int(r['B_official']) for r in rows),
                both_obstacle=sum(int(r['jointly_blocked']) for r in rows))
report = {'tb20':dict(total=tb_counts(tb),discordant=tb_counts(div),discordant_no_anchor_either=tb_counts(nn))}
save('tb_discordant.csv',[{k:r[k] for k in ('task','model','cny','D_id','B_id','D_status','B_status','jointly_blocked','D_official','B_official')} for r in div])

keys = read(SRC/'swe.key.json')
labels = {}
for part in ['a','b']:
    with (HERE/f'swe_{part}.tsv').open(encoding='utf-8-sig',newline='') as f:
        for id,b,e,why in csv.reader(f,delimiter='\t'):
            b,e = int(b), int(e)
            obs = read(SRC/'blind/swe'/f'{id}.json')
            steps = obs['steps']
            assert id not in labels and obs['task']==keys[id]['task']
            assert [s['n'] for s in steps]==list(range(1,len(steps)+1))
            assert 0<=b<=len(steps) and 0<=e<=len(steps) and (not e or b<e)
            labels[id]=(b,e,why)
assert set(labels)==set(keys)
rows=[]
for r in swe:
    item={k:r[k] for k in ('task','model','cny')}
    for short, method in [('D','delta'),('B','recuris')]:
        i=r[short+'_id']
        m=keys[i]
        assert m['method']==method and m['score']==int(r[short+'_official'])
        assert m['task']==r['task'] and m['model']==r['model'] and m['pair']==r['pair']
        b,e,why=labels[i]
        item.update({method+'_'+k:v for k,v in dict(id=i,repro=b,edit=e,note=why,official=m['score']).items()})
    rows.append(item)
assert len({r[m+'_id'] for r in rows for m in ('delta','recuris')})==110
save('swe_pairs.csv',rows)
def breakdown(group, window=None):
    def hit(r,m):
        b=r[m+'_repro']
        return int(0<b and (window is None or b<=window))
    tasks=defaultdict(list)
    counts=defaultdict(int)
    for r in group:
        a,b = hit(r,'delta'),hit(r,'recuris')
        tasks[r['task']].append((a,b))
        counts[str(a)+str(b)] += 1
    info=dict(n=len(group),unique=len(tasks),paired=dict(counts))
    if not group:
        return info
    for idx,m in enumerate(['delta','recuris']):
        info[m]=dict(repro=sum(hit(r,m) for r in group),
                     task_macro_pct=round(100*mean(mean(o[idx] for o in v) for v in tasks.values()),2),
                     pass_count=sum(r[m+'_official'] for r in group),
                     median_first_edit=median(r[m+'_edit'] for r in group if r[m+'_edit']))
    return info
report["swe"]={}
for model in ['all']+sorted({r['model'] for r in rows}):
    group = [r for r in rows if model=='all' or r['model']==model]
    s=report["swe"][model]=breakdown(group)
    s['cumulative_pairs']={str(w):[sum(0<r[m+'_repro']<=w for r in group) for m in ['delta','recuris']] for w in [6,12,20,30]}
report["swe"]["both_edited"] = breakdown([r for r in rows if r['delta_edit'] and r['recuris_edit']])
report["swe"]["exclude_platform_probes"] = breakdown([r for r in rows if r['task'] not in ('pytest-dev__pytest-5840','pylint-dev__pylint-7080')])
for m,other in [('delta','recuris'),('recuris','delta')]:
    report['swe'][m+'_only_reproduced']=breakdown([r for r in rows if r[m+'_repro'] and not r[other+'_repro']])
out=json.dumps(report,ensure_ascii=False,indent=2)
(HERE/'results.json').write_text(out+'\n',encoding='utf-8')
print(json.dumps(report))
