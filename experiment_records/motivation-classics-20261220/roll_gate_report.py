"""Read-only. Split physical calls, logical reviews and controller actions by repair epoch."""
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
import json
from roll_report import records,read

ROOT=Path(__file__).resolve().parent/'rollout-16k-20261222'


def collect(b=ROOT):
    def empty():
        return dict(branches=Counter(),request=Counter(),critic=Counter(),errors=Counter(),ctrl=Counter(),
                    reviews=[],flagged=[],models=Counter(),longest_s=0)
    result=defaultdict(empty)
    partial=Counter()
    for d in sorted((b/'runs').glob('*/*/*/attempt-*')):
        start=read(d/'started.json')
        if not start:
            continue
        repair=read(d/'repair.json').get('repair_id')
        epoch='original' if not repair else ('stream' if repair=='070209b83f760b5c4f40cd4130d38551ea04444bd34b7a9fc2ca2076cfbc9c26' else 'stream2-'+repair[:12])
        group=result[epoch]
        key='/'.join(d.parts[-4:])
        arm=start['arm']
        flag=None
        status='scored' if (d/'official.json').exists() else 'interrupted' if (d/'failed.json').exists() else 'open'
        group['branches'][arm+'_'+status]+=1
        calls={r['uid']:r for r in records(d/'physical.jsonl',partial)}
        logical=defaultdict(list)
        for r in calls.values():
            event=r['event']
            group['request'][event]+=1
            if r['role']=='critic':
                logical[r['step'],r['body_sha']].append(r)
                group['critic']['physical_'+event]+=1
            if event=='start':continue
            if r.get('id_changes'):
                group['request']['ID_changed']+=1
                if event=='ok':group['request']['ID_changed_valid']+=1
                if r.get('unsafe_id_change'):group['request']['ID_changed_conflict']+=1
            if event=='error':
                group['errors'][str(r.get('error'))[:100]]+=1
            if r.get('unknown'):group['request']['unknown']+=1
            if event=='ok':
                if r.get('reasoning_present'):group['request']['with_reasoning']+=1
                if r.get('done'):group['request']['sse_done']+=1
                if r.get('tokens'):group['request']['metered']+=1
                elapsed=r.get('elapsed')
                if elapsed is None:
                    elapsed=round((datetime.fromisoformat(r['finished'])-datetime.fromisoformat(r['started'])).total_seconds(),3)
                if elapsed>235:group['request']['over_235s']+=1
                group['longest_s']=max(group['longest_s'],elapsed)
                model=[r.get(k) for k in ('requested','returned','version','snapshot','fingerprint')]
                group['models'][json.dumps(model)]+=1
        verdicts={}
        for x in records(d/'events.jsonl',partial):
            if x['type']=='tool':
                group['ctrl'][arm+'_tools']+=1
                if arm=='delta' and 'MINI_SWE_AGENT_FINAL_OUTPUT' in x['command']:
                    flag='alternate_marker'
            elif x['type']=='refusal' and 'Submission deferred once' in x['reason']:
                group['ctrl']['deferred']+=1
            for e in x.get('events',[]):
                if e['event']=='roll_initial_plan' and e.get('accepted'):
                    group['ctrl']['planner_accepted']+=1
                if e['event'] in ('critic_plan','critic_invalid'):
                    group['ctrl'][e['event']]+=1
                    verdicts[x['index']]=e.get('decision','invalid')
                    if e['event']=='critic_invalid':flag='invalid_review'
        for (i,h),xs in logical.items():
            state=verdicts.get(i,'interrupted' if status=='interrupted' else 'pending' if status=='open' else 'missing')
            group['critic']['logical']+=1
            group['reviews'].append(dict(slot=key,step=i,task=start['task'],tries=len(xs),outcome=state))
            if state=='missing':flag='missing_review'
        if flag and status=='scored':
            group['flagged'].append(dict(slot=key,task=start['task'],issue=flag))
    return dict(state=read(b/'state.json'),epochs=result,partial=partial)


if __name__=='__main__':print(json.dumps(collect(),ensure_ascii=False,indent=2))
