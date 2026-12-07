"""Online cumulative/ten-task curves and actual publication, never zero-fill missing runs."""
import json,sys
from pathlib import Path
from plan import ARMS


def summarize(root):
    rows={a:json.loads((root/'arms'/a/'status.json').read_bytes()) if (root/'arms'/a/'status.json').exists()
          else {'status':'not_started','results':[],'updates':[]} for a in ARMS}
    complete=set.intersection(*[{r['task_id'] for r in rows[a]['results']} for a in ARMS])
    arms={}
    for arm,state in rows.items():
        results=state['results'];paired=[r for r in results if r['task_id'] in complete]
        rate=lambda group:sum(r['official_score']==1 for r in group)/len(group) if group else None
        arms[arm]={'status':state['status'],'completed':len(results),'success_rate':rate(results),
            'paired_success_rate':rate(paired),'published_updates':sum(bool(u.get('published')) for u in state['updates']),
            'graph_updates':sum(bool(u.get('workflow_changed')) for u in state['updates']),
            'curve':[{'through_episode':end,'count':len(part),'success_rate':rate(part)}
                for end in range(10,101,10) if (part:=[r for r in results if end-10<r['index']<=end])]}
    return {'mode':'online_prequential','paired_tasks':len(complete),'arms':arms,
        'note':'Development grades excluded. Partial blocks report their actual count. Publication and workflow changes are separate.'}


if __name__=='__main__':print(json.dumps(summarize(Path(sys.argv[1])),ensure_ascii=False,indent=2))
