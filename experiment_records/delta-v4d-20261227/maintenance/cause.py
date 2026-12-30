"""Summarize the preserved decision snapshot using only observed data."""
import collections, gzip, json, sys, random, statistics as st, itertools
from pathlib import Path
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent))
import compare
from decision import decide
raw=(here/'at100/snapshot.json.gz').read_bytes()
data=json.loads(gzip.decompress(raw))
allrows=compare.analyze(data)
decision=decide(raw)
assert decision['total']==100 and decision['action']=='stop'
y=json.loads((here/'choices_final.json').read_bytes())
matched={(q['task'],q['n'],q['attempt']):q for q in y if q['score']!=None}
choices=[]
for row in data['rows']:
    z=matched[(row['task'],row['repeat'],int(row['attempt'].split('-')[-1]))]
    assert z['score']==row['score'] and z['point']==row['point']
    choices.append(z)
report={}
def routes(b):
    return dict(n=len(b),passed=sum(x['score'] for x in b),
       runner_up_gap=collections.Counter(round(max(x['scores'])-sorted(x['scores'])[-2],6) for x in b if x['proposed']>1),
       score_qualified_only={str(maxgap):sum(sum(s>=.60 and max(x['scores'])-s<=maxgap+1e-12 for s in x['scores'])>=2 for x in b)
                             for maxgap in (.10,.15,.20)},
       proposed=collections.Counter(x['proposed'] for x in b),shortlist=collections.Counter(x['shortlist'] for x in b),
       excluded=sum((collections.Counter(x['excluded']) for x in b),collections.Counter()),
       different=sum(x['alternative'] for x in b),expected_non_top=sum(x['alternative_p'] for x in b),
       first_bound=sum(x['first_bound']==x['selected'] and x['first_active']==x['selected'] for x in b),
       active_alternatives=sum(x['alternative'] and x['first_bound']==x['selected']==x['first_active'] for x in b),
       switched=sum(x['switches'] for x in b),executed_switches=sum(x['executed_switches'] for x in b),
       planner_calls=sum(x['planner_calls']for x in b),planner_accepted=sum(x['planner_accepted']for x in b),
       planner_errors=sum((collections.Counter(x['planner_errors']) for x in b),collections.Counter()))
report['routes']={bench:routes([z for z in choices if bench=='All' or z['bench']==bench])
                  for bench in ('All','SWE-Verified','TB2.1','AppWorld')}
m=compare.evaluator()
common,_=compare.matched(json.loads(gzip.decompress(compare.frozen('features.json.gz')))['rows'],data['rows'],m.ARMS)
bytask=collections.defaultdict(dict)
for row in allrows['by_checkpoint']:bytask[row['task']][row['arm']]=row['D']
gaps={}
for a in m.ARMS[:-1]:
    rng=random.Random(2712)
    differences=[x['delta_v4d']-x[a] for x in bytask.values()]
    assert len(differences)==20
    samples=sorted(st.mean(rng.choices(differences,k=20)) for _ in range(10000))
    gaps[a]=dict(mean=st.mean(differences),positive=sum(x>0 for x in differences),negative=sum(x<0 for x in differences),
                 descriptive_bootstrap_95=[samples[250],samples[9749]])
report['paired_differences']=gaps

# AppWorld feature intersection divided by union is exactly 1-D.
# Break out shared coarse client tokens without reclassifying any trajectory.
app={}
for a in m.ARMS:
    shared=collections.Counter()
    size=[]
    details={}
    for task,group in common.items():
        if next(iter(group.values()))[a]['bench']!='AppWorld':continue
        values=[]
        for i,j in itertools.combinations(group,2):
            w=min([12]+[len(y['actions']) for n in (i,j) for y in group[n].values()])
            if w==0:continue
            x,y=[m.representation(group[n][a]['actions'][:w],'target') for n in (i,j)]
            c=collections.Counter({s:1/len(x|y) for s in x&y})
            values.append((w,c))
        if not values:continue
        contribution=sum((c for _,c in values),collections.Counter())
        for k,v in contribution.items():shared[k]+=v/len(values)
        assert abs(1-sum(contribution.values())/len(values)-bytask[task][a])<1e-10
        details[task]=dict(pairs=len(values),windows=[w for w,c in values],D=bytask[task][a],counts={code:sum(code in m.representation(rep[a]['actions'][:12],'target') for rep in group.values()) for code in ('client:run','client:read','find:_','run:_')})
        size.append(len(values))
    app[a]=dict(D=1-sum(shared.values())/len(size),overlap={k:v/len(size) for k,v in shared.most_common(8)},
                client=sum(shared[k] for k in ('client:read','client:run'))/len(size),details=details)
report['app']=app
out=here/'at100/causes.json'
out.write_text(json.dumps(report,indent=2))
for k,v in report['routes'].items():print(k,v)
print(gaps)
for a,v in app.items():print(a,round(v['D'],4),round(v['client'],4),[(k,round(x,3)) for k,x in list(v['overlap'].items())[:5]])
print('Selected examples', {k:v for k,v in app['delta_v4d']['details'].items() if k in ('042a9fc_3','b6d1104_1')})
