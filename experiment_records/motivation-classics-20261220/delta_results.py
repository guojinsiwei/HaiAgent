"""Read-only compact status. --export writes shuffled proposal IDs, no arm names."""
import itertools,statistics,json,sys,csv
from collections import Counter,defaultdict
from pathlib import Path
from wire import ROOT,read,save,serial,now
from analyze import surface, valid_pair_breadth,pair_stats
from delta_pair_report import summarize
B=ROOT/'delta01'/'confirmed'
def usage(root):
    receipts={}
    for f in root.rglob('calls.jsonl'):
        for x in f.open('rb'):
            if not x.endswith(b'\n'):continue
            r=json.loads(x)
            receipts[r['uid']]=r
    rv=list(receipts.values())
    def tok(x):
        u=x.get('usage')or{}
        return u.get('total_tokens')or sum(u.get(k)or 0 for k in ('input_tokens','output_tokens','cache_read_input_tokens','cache_creation_input_tokens'))
    return dict(counts=Counter(r['event']for r in rv),errors=Counter(r.get('error','')[:55]for r in rv if r['event']=='error'),
       roles=Counter(x['role']for x in rv if x['event']=='ok'),known_tokens=sum(map(tok,rv)),
       no_usage=sum(1 for x in rv if x.get('posted',True) and x['event']!='start' and not tok(x)),
       versions=Counter('|'.join(str(x.get(k)or'?')for k in ['provider','group','endpoint','model_requested','model_returned','version','system_fingerprint','peer'])for x in rv))
def proposals(root,export=False):
    ds=read(root/'design.json');arms=ds['spec']['arms']
    jobs=ds['spec']['jobs'];grid=defaultdict(lambda:defaultdict(list));blind=[]
    complete=accepted=planned=native=0
    for t,idx,b in jobs:
        d=root/t/str(idx)/str(b)
        if not (d/'done.json').exists():continue
        p=read(d/'done.json')
        assert p['plan']==ds['id']
        complete+=1
        if idx==5:
            planned+=1;accepted+=int(bool(p['accepted']));native+=int(p['native'])
        for a in arms:
            r=read(d/a/'choice.json')
            assert r['arm']==a and r['history_sha']==p['history_sha'] and r['plan']==ds['id']
            grid[t,idx][a].append(r)
            blind.append(dict(task=t,index=idx,id=r['blind'],command=r['command']))
    if export:
        blind.sort(key=lambda x:(x['task'],x['index'],x['id']))
        (root/'blind.jsonl').write_bytes(b''.join(serial(x)+b'\n'for x in blind))
        with (root/'blank-labels.csv').open('w',newline='',encoding='utf-8')as f:
            c=csv.writer(f);c.writerow(['id','hypothesis','discriminating','justification'])
            for r in blind:c.writerow([r['id'],'','',''])
    labels={}
    if (root/'adjudicated.csv').exists():
        with (root/'adjudicated.csv').open(encoding='utf-8-sig',newline='')as f:
            for r in csv.DictReader(f):
                if not r['hypothesis']:continue
                assert r['id'] not in labels and r['discriminating']in ('0','1')
                assert r['hypothesis']!='NONE' or r['discriminating']=='0'
                labels[r['id']]=r
    outcome=dict(completed_draw_blocks=complete,possible=240,scheduled=planned,native=native,accepted=accepted)
    opening=[row for (t,i),g in grid.items() if i==0 for draws in g.values() for row in draws]
    # Counterfactual, applying the identical reconnaissance constraint to every arm.
    # This is not a substitute for the normal mini command parser or actual dispatch.
    if opening:
        from delta_common import node_call
        passes=node_call('delta_opening.mjs',opening)
        outcome['opening_reconnaissance_filter']={a:dict(total=sum(r['arm']==a for r in opening),
            eligible=sum(passes[r['blind']] for r in opening if r['arm']==a))for a in arms}
    for i in (0,5):
        stats=defaultdict(list)
        for (t,idx),g in grid.items():
            if idx!=i or any(len(g[a])!=4 for a in arms):continue
            group={}
            for a in arms:
                cmds=[z['command'] for z in g[a]]
                m=surface(cmds)
                if all(z['blind'] in labels for z in g[a]):
                    tags=[labels[z['blind']]for z in g[a]]
                    assert all(c or tag['hypothesis']=='NONE'for c,tag in zip(cmds,tags))
                    m['breadth_two_valid']=valid_pair_breadth(cmds,tags)
                    m['distinct_targets']=len({tag['hypothesis'] for tag in tags if tag['discriminating']=='1'})
                group[a]=m
            for k in ('distinct','valid','distance','breadth_two_valid','distinct_targets'):
                if all(group[a].get(k)!=None for a in arms):stats[k].append([group[a][k]for a in arms])
        outcome[str(i)]={k:dict(n=len(v),means={a:round(statistics.mean(x),4)for a,x in zip(arms,zip(*v))},
                  delta_minus_fixed=pair_stats([r[2]-r[0]for r in v]),delta_minus_ead=pair_stats([r[2]-r[1]for r in v]),
                  delta_at_high_minus_ead=pair_stats([r[3]-r[1]for r in v])) for k,v in stats.items()}
    return outcome
def report():
    status=read(B/'state.json')
    status['transport']=usage(B/'acceptance')
    for tag in ('pair2','proposals','full'):
        root=B/tag
        if not (root/'design.json').exists():continue
        rec=usage(root)
        if tag=='pair2':
            x=summarize(root)
            rec['arms']=x['arms']
            for k in ['early','reveal']:
                rec[k]={q:y for q,y in x[k].items()if q in ('matched_blocks','used_blocks','families','means','exact_test','contrasts')}
        if tag=='proposals':rec['paired']=proposals(root,'--export'in sys.argv)
        if tag=='full':
            grades={f.parent.parent.name:read(f)['score']for f in root.glob('*/attempt-*/official.json')}
            done={f.parent.parent.name:read(f)for f in root.glob('*/attempt-*/solved.json')}
            interrupted={f.parent.parent.name for f in root.glob('*/attempt-*/failed.json')}
            started={f.parent.parent.name for f in root.glob('*/attempt-*/started.json')}
            rec.update(started=len(started),completed=len(done),graded=len(grades),passed=sum(grades.values()),
                   failed_attempt_tasks=sorted(interrupted),completions_using_planner=sum('semantic_planner'in r['roles']for r in done.values()))
        status[tag]=rec
    return status
if __name__=='__main__':
    x=report()
    if '--export'in sys.argv:save(B/'summary.json',dict(asof=now(),report=x))
    print(json.dumps(x,ensure_ascii=False))

