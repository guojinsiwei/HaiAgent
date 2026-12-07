"""Read official task grades and small action/decision excerpts from the frozen WZ7 traces."""
import inspect
import json
import sys
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[1]
sys.path.insert(0, str(WORK / "SAGE_v6/experiments"))
from server_command import run


def collect():
    from collections import Counter
    from pathlib import Path
    from hashlib import sha256
    import json
    import sys
    spec = json.load(sys.stdin)
    root = Path('/data/share/lizh639/sage-v9-v10-wz7-paired30-20261206')
    tasks = json.loads((root / 'tasks.json').read_text())
    cases = []
    for task in tasks:
        tid = task['id']
        scores = spec[tid]
        row = dict(id=tid, task=task['instruction'], arms={})
        divergent = len(set(scores['scores'].values())) > 1
        for arm in ('v4','v9','v10'):
            path = Path(scores['v4_path']).parent if arm == 'v4' else root/arm/'test'/tid/scores['attempt']
            g = json.loads((path/'grade.json').read_bytes())
            assert g['task_sha256']==sha256(json.dumps(task,sort_keys=True).encode()).hexdigest()
            assert g['score']==scores['scores'][arm] and g['status']=='graded'
            result = json.loads((path/'result.json').read_bytes())
            raw = (path/'events.jsonl').read_bytes()
            events = [json.loads(l) for l in raw.splitlines()]
            counts = Counter(e['event'] for e in events)
            types = Counter(e['action']['kind'] for e in events if e['event']=='dispatch')
            rec = dict(path=str(path), events_sha256=sha256(raw).hexdigest(), grade_sha256=sha256((path/'grade.json').read_bytes()).hexdigest(),
                       score=g['score'], status=result['status'], actions=result['actions'], tokens=g.get('total_tokens',result.get('tokens')),
                       calls=result['calls'], events=dict(counts), action_kinds=dict(types))
            criteria = {}
            review = None
            for e in events:
                if e['event'] == 'verification_criteria':
                    criteria = e
                if e['event'] == 'reply' and e.get('role') in {'critic','repair'}:
                    text = e['text'].strip()
                    if text.startswith('```') and text.endswith('```'):
                        text = text.split('\n',1)[-1][:-3].strip()
                    try:
                        candidate = json.loads(text)
                    except ValueError:
                        continue
                    if isinstance(candidate,dict) and candidate.get('accept') and 'checks' in candidate:
                        review = {'criteria':criteria.get('criteria',[]),'verdict':candidate}
            if result['status']=='verified' and review:
                assert review['verdict']['evidence']==result['detail']
                rec['accepted_review']=review
            if divergent:
                details=[]
                step=0
                for e in events:
                    kind=e['event']
                    if kind=='dispatch':
                        step+=1
                        a=e['action']
                        details.append([step,'action',a])
                    if kind in ('completion_rejected','verification_criteria','invalid_action','repeated_action','critic_evidence_conflict','critic_evidence_unresolved','blocked','plan'):
                        details.append([step,kind,{k:v for k,v in e.items() if k not in ('event','at','frame')}])
                    if kind=='memory_observation':
                        o=e['observation']
                        details.append([step,kind, dict(evidence=o['evidence'],progress=o['progress'],replan=o['replan'],probe=o.get('probe',{}))])
                rec.update(detail=details,answer=result.get('answer'), termination=result.get('detail'))
            row['arms'][arm]=rec
        cases.append(row)
    print(json.dumps(cases))


if __name__=='__main__':
    original=WORK/'projects/sage-v9-v10-wz7-paired30-20261206'
    baseline={r['task_id']:r for r in json.loads((WORK/'SAGE_v7/audit/historical-pairing.json').read_bytes())['rows']}
    status=json.loads((original/'status-final.json').read_bytes())['arms']
    retry={r['task']:r for r in json.loads((original/'comparison-recovery.json').read_bytes())['recovery'].values()}
    spec={}
    for arm, data in status.items():
        for g in data['completed']:
            tid=g['task']
            baseline_row=baseline[tid]
            row=spec.setdefault(tid,dict(scores={'v4':baseline_row['v4_effective_score']},v4_path=baseline_row['v4_grade_path'],
                                         attempt='attempt-002' if tid in retry else 'attempt-001'))
            row['scores'][arm]=retry[tid]['results'][arm]['score'] if tid in retry else g['score']
    rows=json.loads(run(inspect.getsource(collect)+'\ncollect()',json.dumps(spec),timeout=90))
    (HERE/'paired-traces.json').write_text(json.dumps(rows,ensure_ascii=False,indent=1)+'\n',encoding='utf-8')
    print('tasks',len(rows),'detailed tasks',sum('detail' in r['arms']['v4'] for r in rows))
