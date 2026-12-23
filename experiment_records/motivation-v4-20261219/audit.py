"""Summarize local extracted features. No provider calls."""
import csv,json
from pathlib import Path
from collections import Counter,defaultdict
D=Path(__file__).resolve().parent
rows=[json.loads(s) for s in (D/'telemetry.jsonl').read_text(encoding='utf8').splitlines()]
assert len(rows)==125 and len({(x['arm'],x['id']) for x in rows})==125
out={};reviews=[]
for arm in ('delta_v4','recuris','delta_v4g'):
    group=[x for x in rows if x['arm']==arm]
    counts=Counter()
    for x in group:
        counts['tasks']+=1
        counts['requests']+=x['requests']
        assert x['versions']==[['gpt-6.2-sol',None,None,None,x['requests']]]
        counts['passes']+=x.get('rescore',x['score'])
        if arm=='recuris':
            for _,card in x['panels']:
                assert card==[['terminal_closed_loop','1d0a3b6db0ffabbce5de']]
                counts['panels_same_seed']+=1
            assert x['panels']
            checks=x['verify']
            counts['verifications']+=len(checks)
            counts['verified_tasks']+=bool(checks)
            counts['unknown_exit']+=sum(v[2] is None for v in checks)
            counts['all_exit0']+=bool(checks) and all(v[2]==0 for v in checks)
            counts['all_exit0_failed']+=bool(checks) and all(v[2]==0 for v in checks) and not x.get('rescore',x['score'])
            continue
        reads=[a for a in x['actions'] if 'new' in a and a['fresh']]
        counts['first_path_offset_limit']+=len(reads)
        counts['no_new_numbered_line']+=sum(a['new']==0 for a in reads)
        counts['tasks_with_no_new']+=any(a['new']==0 for a in reads)
        seen=defaultdict(list)
        for p in x['plans']:
            counts['planner_requests']+=1
            counts['switches']+=p['status']=='semantic_route_switched'
            counts['switches_with_executions']+=p['status']=='semantic_route_switched' and bool(p['acted'])
            assert len(dict(p['reviews']))==len(p['reviews'])
            for m in p['memories']:
                decision=dict(p['reviews']).get(m['id'])
                assert m['identity']
                line=dict(task=x['id'],arm=arm,wave=x['wave'],job=x['job'],id=m['id'],identity=m['identity'],line=p['line'],origin=m['origin'],current=m['current'],decision=decision)
                reviews.append(line)
                seen[m['identity']].append(line)
                counts['displays']+=1
                counts['reviewed']+=bool(decision)
        counts['tasks_with_memory']+=bool(seen)
        for key,appearances in seen.items():
            assert len(set(a['id'] for a in appearances))==1
            counts['memories']+=1
            counts['shown_twice_or_more']+=len(appearances)>=2
            labels=[a['decision'] for a in appearances if a['decision']]
            counts['reviewed_twice_or_more']+=len(labels)>=2
            counts['changed_decision']+=len(set(labels))>=2
            counts['unchanged_decision']+=len(labels)>=2 and len(set(labels))==1
    out[arm]=dict(counts)
with (D/'memory.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,list(reviews[0]))
    w.writeheader();w.writerows(reviews)
(D/'audit.json').write_text(json.dumps(out,indent=2),encoding='utf8')
print(json.dumps(out,indent=2))
