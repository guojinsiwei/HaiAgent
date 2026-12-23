"""Summarize goal checks separately from the public Critic and official scores."""
from collections import Counter
from report import get, logs, report, root
import json,sys


def audit(result):
    totals=Counter()
    outcomes=Counter()
    events=Counter()
    bindings=Counter()
    details={}
    for row in result['rows']:
        if row['arm']!='delta_v4g' or row['state']=='waiting':
            continue
        folder=root/'runs'/row['job']/'parent/audit/kz'
        subjects=Counter()
        status=Counter()
        reviewed=Counter()
        for path in folder.glob('*.json'):
            state=get(path).get('full',{})
            for goal in state.get('subgoals',{}).get('items',{}).values():
                subjects['goals']+=1
                subjects['with_registered_check']+=int(bool(goal['definition'].get('verification')))
                subjects['with_any_assessment']+=int(goal.get('checks',0)>0)
                subjects['total_checks']+=goal.get('checks',0)
                status[goal['status']]+=1
                if goal['status']=='check_passed':
                    proof=goal.get('proof') or {}
                    current=proof.get('evidence') and proof.get('revision')==goal['revision']
                    subjects['current_proof']+=int(bool(current))
        for path in folder.glob('*.jsonl'):
            for entry in logs(path):
                kind=entry.get('event','')
                if 'goal' in kind or kind.startswith(('critic','semantic_plan')):
                    events[kind]+=1
                if kind=='goal_observation_binding':
                    verdict='rejected' if entry.get('error') else ('passed' if entry.get('passed') else 'needs_work')
                    bindings[(entry.get('source') or 'unknown')+'_'+verdict]+=1
                if kind=='critic_review':
                    reviewed['accepted' if entry.get('accepted') else 'not_accepted']+=1
        outcomes.update(status)
        totals.update(subjects)
        totals['jobs_with_goals']+=int(subjects['goals']>0)
        totals['jobs_with_assessments']+=int(subjects['with_any_assessment']>0)
        details[row['job']]=dict(task=row['id'],score=row['score'],counts=subjects,status=status,critic_reviews=reviewed)
    return dict(time=result['time'],totals=totals,goals=outcomes,events=events,
                observation_attempts=bindings,details=details)


if __name__=='__main__':
    value=audit(report())
    if '--brief' in sys.argv:value.pop('details')
    print(json.dumps(value,ensure_ascii=False))
