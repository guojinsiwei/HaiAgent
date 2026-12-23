"""Read-only R9 inspection. Aggregate live physical identities without exposing prompts or secrets."""
from collections import Counter,defaultdict
from pathlib import Path
import json,sys
from engine import ROOT,read,digest
from preflight_g2 import key

def read_log(path):
    if path.exists():
        with path.open() as stream:
            for line in stream:
                if line.endswith('\n'):yield json.loads(line)

def report():
    cfg=read('campaign.json')
    p=read('progress.json')
    print('SCOPE',cfg['name'],cfg['train'],cfg['validation'],p['phase'],p['status'],
          'active',len(p['active']),'waiting',len(p['waiting']))
    for phase in ('train9','validation9'):
        manifest=Path(phase+'-cases.json')
        if not manifest.exists():continue
        batch=read(manifest)
        assert batch['tag']==digest([cfg,phase,batch['cases']])
        ids=Counter();total=Counter();by_action=Counter()
        families=defaultdict(dict)
        for case in batch['cases']:
            job=key(case);root=ROOT/'runs'/job
            if not root.is_dir():continue
            total['assigned']+=1
            a=root/'child/audit';task=case['task']
            f=case['policy']['r6']['r7']['fork9']
            act=f['action'];exp=digest([batch['tag'],task,case['policy']])
            if (a/'fork9-proof.json').exists():
                b=read(a/'fork9-proof.json')
                assert b['opening']==f['expected'] and b['action']==act and b['experiment']==exp
                total['bound']+=1
                families[task][act]=b['opening']
            ev=list(read_log(a/'provider-events.jsonl'))
            calls=[e for e in ev if e['event']=='request']
            req={e['lease']:e for e in calls}
            if calls:
                first=calls[0]
                assert first['logical_request']==f['cut']['at']+1 and first['role']==(
                    'solver' if act=='continue' else 'semantic_planner')
                assert all(c['peer']==cfg['peer'] and c['requested_model']==cfg['model'] and
                    c['endpoint']==cfg['endpoint'] and c['task']==task and c['experiment']==exp for c in calls)
                total['started']+=1
            total['requests']+=len(calls)
            total['settled']+=sum(e['event']=='settlement_accepted' for e in ev)
            identities=[e for e in ev if e['event']=='llm_identity']
            total['missing_identity']+=len(calls)-len(identities)
            for e in identities:
                c=req[e['lease']]
                ids[c['role'],e.get('returned_model'),e.get('model_version'),e.get('model_snapshot'),e.get('system_fingerprint')]+=1
            journals=list((a/'kz').glob('*.jsonl'))
            if len(journals)==1:
                selected=False
                for e in read_log(journals[0]):
                    if e['event']=='fork9_selected':selected=True
                    if e['event']=='request_admitted' and e.get('role')=='solver' and e.get('usage',{}).get('requests',0)>f['cut']['at']:
                        total['postfork_solver']+=1
                        break
                if selected:by_action[act,'adopted']+=1
            if (root/'outcome.json').exists():
                z=read(root/'outcome.json')
                total[z['status']]+=1
                by_action[act,z['status']]+=1
                if z['status']=='scored':by_action[act,'passed']+=z['candidate']['score']
                else:print('ERROR',task,act,z.get('reason'))
            elif '--detail' in sys.argv:
                print(task,act,job,len(calls),len(identities),calls[-1]['role'] if calls else '-')
        assert all(len(set(x.values()))==1 for x in families.values())
        print(phase,dict(total),'complete_triples',sum(len(x)==3 for x in families.values()))
        print('ACTIONS',dict(by_action))
        print('IDENTITIES',dict(ids))
    for name in ('HOLD','controller-error.json','policy9.json','validation9-results.json'):
        if Path(name).exists():print('PRESENT',name)

if __name__=='__main__':report()
