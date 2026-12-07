"""Read-only 300-task online learning curves, excluding development episodes."""
import json,sys
from pathlib import Path


def summarize(root):
    arms=('full','without_local','without_task','without_collaboration')
    states={a:json.loads((root/'arms'/a/'status.json').read_bytes()) for a in arms}
    paired=set.intersection(*[{r['task_id'] for r in s['results']} for s in states.values()])
    report={'target_per_arm':300,'paired_tasks':len(paired),'arms':{}}
    def rate(rows):return sum(r['official_score']==1 for r in rows)/len(rows) if rows else None
    for arm,state in states.items():
        rows=state['results'];updates=state['updates']
        report['arms'][arm]={'status':state['status'],'completed':len(rows),'success_rate':rate(rows),
            'paired_success_rate':rate([r for r in rows if r['task_id'] in paired]),
            'learning_attempts':len(updates),'published_updates':sum(bool(u.get('published')) for u in updates),
            'workflow_updates':sum(bool(u.get('workflow_changed')) for u in updates),
            'curve':[{'through_episode':end,'count':len(part),'success_rate':rate(part)}
                for end in range(10,301,10) if (part:=[r for r in rows if end-10<r['index']<=end])]}
    return report


if __name__=='__main__':print(json.dumps(summarize(Path(sys.argv[1])),ensure_ascii=False,indent=2))
