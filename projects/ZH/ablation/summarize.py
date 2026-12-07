"""Keep missing/error episodes explicit; compute paired scores only on complete pairs."""
import argparse,json
from pathlib import Path

def summarize(root):
    root=Path(root);meta=json.loads((root/'experiment.json').read_text());arms=meta['plan']['arms'];rows=[]
    for task_id in meta['tasks']:
        task=root/task_id
        values={}
        for arm in arms:
            file=task/arm/'result.json'
            if file.exists():values[arm]=json.loads(file.read_text())
        usable=lambda v:isinstance(v.get('official_score'),(int,float)) and not v.get('error') and not v.get('grading_error')
        complete=all(a in values and usable(values[a]) for a in arms)
        rows.append({'task':task.name,'complete_pair':complete,'results':values})
    paired=[r for r in rows if r['complete_pair']]
    return {'tasks':rows,'complete_pairs':len(paired),'collaboration_effect_available':meta['plan']['collaboration_effect_available'],
        'means':{a:{'official_score':sum(r['results'][a]['official_score'] for r in paired)/len(paired),
                   'total_accounted_cny':sum(r['results'][a]['total_accounted_cny'] for r in paired)/len(paired),
                   'model_requests':sum(r['results'][a]['model_requests'] for r in paired)/len(paired)} for a in arms} if paired else {}}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('directory');a=p.parse_args()
    print(json.dumps(summarize(a.directory),ensure_ascii=False,indent=2))
