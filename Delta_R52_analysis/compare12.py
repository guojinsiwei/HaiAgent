"""Merge only a completed replacement in memory and keep the original 11-pair data."""
from collections import Counter
import json
import compare as initial


def main():
    retry = json.loads((initial.BASE/'retry_observation.json').read_text(encoding='utf-8-sig'))
    assert retry['retry_of']==initial.raw['r51']['experiment']
    assert retry['source']==initial.raw['r51']['source']
    task=retry['task']
    old=initial.r51[task]
    assert old['score'] is None and retry['row']['score'] in (0,1)
    initial.r51={**initial.r51,task:retry['row']}
    tasks=list(initial.r5)
    assert len(tasks)==12 and all(initial.r5[t]['score']==initial.r51[t]['score'] for t in tasks)
    totals=Counter()
    for t in tasks:
        events=initial.r51[t]['policy']
        totals['tasks_with_update']+=int(any(e['event']=='r5_policy_update' for e in events))
        totals.update(e['event'] for e in events)
        totals['matched_recommendation_executed']+=sum(e['event']=='r5_executed' and e['adopted'] for e in events)
    out=dict(retry=retry['experiment'],original=retry['retry_of'],policy=totals,
             all=initial.summarize(tasks,True),
             joint_pass=initial.summarize([t for t in tasks if initial.r5[t]['score']],True),
             joint_fail=initial.summarize([t for t in tasks if not initial.r5[t]['score']],True),
             recommendation=initial.summarize([t for t in tasks if initial.advised(t)]),
             no_recommendation=initial.summarize([t for t in tasks if not initial.advised(t)]))
    out['r51_additional_interrupted_usage']={k:old[k] for k in ('requests','tokens','usage')}
    out['r51_including_interruption']={k:out['all']['r51'][k]+old[k] for k in ('requests','tokens')}
    (initial.BASE/'comparison12.json').write_text(json.dumps(out,indent=2)+'\n',encoding='utf-8')
    print(out['all']['delta'])
    print(out['all']['sensitivity'])
    print(out['policy'])


if __name__=='__main__':
    main()
