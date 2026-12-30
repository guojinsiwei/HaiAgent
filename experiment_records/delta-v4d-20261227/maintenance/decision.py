"""One decision at the first snapshot with >=100 independent graded continuations.
No action on a partial snapshot, tie, unavailable measurement or a changed release.
"""
import hashlib,json,gzip,datetime,sys,statistics,itertools
from pathlib import Path
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent))
import compare
plans={'swe0':'a72c746a966944e73ce148e79603fca0299805dd5ef360123fc55978ada4991f',
       'swe1':'72b07d3383de0be08156baa92ff3f96e368d2d3db00bb93a4de262c5447a6b37',
       'tba':'898e67715397e13bd2050e8f0560853cdb82d9a50037b732207de4cd9214dce1'}
source='7a6bb7b30210f976fd4a775a1048133594f95551e1b1bfd68de3163fd636afa8'
controls=['rb','high','eager']
def decide(raw):
    batch=json.loads(gzip.decompress(raw))
    assert batch['plans']=={label:dict(plan=h,source=source) for label,h in plans.items()}
    results=compare.analyze(batch)
    allrow={x['arm']:x for x in results['summary'] if x['group']=='All'}
    scores={k:r['D'] for k,r in allrow.items()}
    # Separately reconstruct the same window and task weights from raw features.
    hist=json.loads(gzip.decompress(compare.frozen('features.json.gz')))['rows']
    common,_=compare.matched(hist,batch['rows'],list(scores))
    pairs=0
    d={a:[] for a in scores}
    for task,repeats in common.items():
        distances={a:[] for a in scores}
        for i,j in itertools.combinations(repeats,2):
            w=min([12]+[len(z['actions']) for k in (i,j) for z in repeats[k].values()])
            if not w:continue
            pairs+=1
            for a in scores:
                x,y=({f for step in repeats[k][a]['actions'][:w] for f in step} for k in (i,j))
                distances[a].append(len(x^y)/len(x|y))
        for a in scores:
            if distances[a]:d[a].append(statistics.mean(distances[a]))
    for k,r in allrow.items():
        assert r['pairs']==pairs and len(d[k])==r['tasks']
        assert d[k] and abs(statistics.mean(d[k])-scores[k])<1e-12
    ref=allrow[compare.NEW]
    n=len(batch['rows'])
    action='wait' if n<100 else 'stop' if all(scores[compare.NEW]<scores[a] for a in controls) else 'continue'
    return dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),total=n,
                common=ref['common'],support=ref['tasks'],slots=ref['slots'],pairs=pairs,D=scores,
                pass_common={k:r['passed'] for k,r in allrow.items()},
                controls=controls,action=action,sha256=hashlib.sha256(raw).hexdigest(),
                source=source,plans=plans)
if __name__=='__main__':
    dest=here/'at100'
    raw=(dest/'snapshot.json.gz' if (dest/'snapshot.json.gz').exists() else compare.CACHE).read_bytes()
    result=decide(raw)
    if result['total']>=100 and not dest.exists():
        dest.mkdir()
        (dest/'snapshot.json.gz').write_bytes(raw)
        (dest/'decision.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result))
