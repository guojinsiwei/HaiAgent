"""Build a self-contained report with no network resources."""
from pathlib import Path
import csv,json
from statistics import mean
D=Path(__file__).resolve().parent
def csvdata(f):return list(csv.DictReader((D/f).open(encoding='utf-8-sig')))
rows=csvdata('choice_task.csv')
raw=csvdata('positions.csv')
alt=[json.loads(x) for x in (D/'paraphrase.jsonl').read_text(encoding="utf8").splitlines()]
from score import distribution
names=['xarray 属性来源','xv6 闹钟调用','OpenLibrary 角色','棋子识别','SQL 等价性','日志等级']
keys=['xarray','traps','openlibrary','chess','query','log-summary']
plots={}
for temp in (0.3,1.0):
    for ref in ('effect','vs_neutral','wording'):
        vals=[]
        for key in keys:
            t=[]
            for state in ['early','stable','changed']:
                z=next(x for x in rows if key in x['task'] and x['state']==state and float(x['T'])==temp)
                num=float(z[ref]) if ref!='wording' else mean(distribution(x,temp)[int(state=='changed')] for x in alt if x['task']==z['task'] and x['state']==state)-float(z['none'])
                t.append(num*100)
            vals.append(t)
        vals.append(list(map(mean,zip(*vals))))
        plots[str(temp)+'-'+ref]=vals
assert len(alt)==108
tmpl=(D/'template.html').read_text(encoding='utf8')
(D/'report.html').write_text(tmpl.replace('__DATA__',json.dumps(plots)).replace('__LABELS__',json.dumps(names+['六题平均'],ensure_ascii=False)),encoding='utf8')
