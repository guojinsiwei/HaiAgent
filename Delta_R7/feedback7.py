"""Join measured interventions to a verified first fork. Retain all scored arms."""
import json
from collections import Counter


def events(path):
    return [json.loads(s) for s in path.read_bytes().splitlines() if s.strip()]


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def matches(ev, locator):
    raw=ev.get('command')
    if not isinstance(raw,str):
        return False
    if ev['tool']!='bash':
        raw=raw.removeprefix(ev['tool']+' ').lstrip()
    if raw.lstrip().startswith(('[','{')):
        try:
            fields=json.loads(raw)
        except ValueError:
            return False
        return isinstance(fields,dict) and any(isinstance(fields.get(k),str) and locator in fields[k]
            for k in ('path','file','filePath','file_path','pattern','command','query','include','glob'))
    return locator in raw


def trace(z, log):
    positions={}
    for i,e in enumerate(log):
        name=e['event']
        if name in ('train_decision','r7_decision','r7_prediction','r7_delivered','r7_observed',
                    'r7_reconsider','r7_route_decision','r7_abstained'):
            require(name not in positions,'duplicate '+name)
            positions[name]=i
    def event(name):
        return log[positions[name]]
    d=event('r7_decision')
    require(event('train_decision')['r7']=={k:d[k] for k in event('train_decision')['r7']},'context drift')
    rule=z['policy']['r6']['r7']['rules'][0]
    require(d['action']==rule['action']==z['action'] and d['features']==rule['when'] and
            d['preference']==rule['preference'] and d['at']=='opening' and d['revision']==1,'wrong option')
    stages=['train_decision','r7_decision','r7_prediction','r7_delivered','r7_observed']
    recorded=[k for k in stages if k in positions]
    require(recorded==stages[:len(recorded)] and
            [positions[k] for k in recorded]==sorted(positions[k] for k in recorded),'event order')
    out=dict(features=d['features'],action=d['action'],proposed='r7_prediction' in positions,
             delivered='r7_delivered' in positions,observed=False,reviewed=False)
    if 'r7_prediction' not in positions:
        return out
    proposal=event('r7_prediction')
    a=proposal['trial']
    require(all(proposal[k]==d[k] for k in ('anchor','revision','route','action')) and
            a['basis'] in d['observations'] and (not a['memory'] or a['memory'] in d['memories']),
            'unbound prediction')
    out.update(axis=a['axis'],memory=a['memory'])
    if 'r7_observed' not in positions:
        return out
    observed=event('r7_observed')
    delivery=event('r7_delivered')
    require(delivery['messageId'] and all(delivery[k]==observed[k]==d[k] for k in ('anchor','route','revision')),
            'unbound delivery')
    evidence=[x['evidence'] for x in log[positions['r7_delivered']+1:] if x['event']=='outcome'
              and x['evidence']['id']==observed['id']]
    require(len(evidence)==1,'missing receipt')
    ev=evidence[0]
    require(ev['callId']==observed['callId'] and ev['semanticRoute']==d['route'] and
            ev['tool']==observed['tool']==a['tool'] and matches(ev,a['locator']) and
            int(ev['id'][1:])>int(d['anchor'][1:]) and ev['complete'] and ev['executed'] and
            ev['before']==ev['after'] and not any(ev.get(k) for k in
            ('nativeToolError','jobStage','timedOut','aborted','signal')),'unbound receipt')
    out.update(observed=True,observation=ev['id'])
    if 'r7_route_decision' in positions:
        decision=event('r7_route_decision')
        require(positions['r7_observed']<positions['r7_reconsider']<positions['r7_route_decision'] and
                decision['observation']==ev['id']==event('r7_reconsider')['id'] and
                decision['from']==d['route'] and decision['anchor']==d['anchor'] and
                decision['revision']==d['revision']+1,'wrong review')
        out.update(reviewed=True,outcome=decision['result'],route=decision['action'])
    return out


def audit(z,folder):
    if z['status']!='scored':
        return z
    try:
        log=events(next((folder/'kz').glob('*.jsonl')))
        proof=json.loads((folder/'prefix-proof.json').read_bytes())
        require(proof['verified'] and proof['state_sha256']==z['prefix']['state_sha'] and
                proof['prefix_sha256']==z['prefix']['sha'] and proof['experiment']==z['experiment'],
                'prefix proof')
        t=trace(z,log)
        z['trace7']=t
        if t['observed']:
            def arm(r,action):
                return dict(action=action,executed=True,score=r['score'],tokens=r['tokens'])
            candidate=arm(z['candidate'],z['action'])
            candidate['preference']=z['policy']['r6']['r7']['rules'][0]['preference']
            z['pair']=dict(task=z['task'],domain=z['domain'],split=z['row']['split'],
                    group=z['row']['group'],anchor=z['prefix']['state_sha'],features=t['features'],
                    control=arm(z['native'],'continue'),candidate=candidate)
    except (OSError,StopIteration,TypeError,KeyError,ValueError,IndexError) as e:
        z['binding_error']=str(e)[:140]
    return z


def summarize(rows):
    out={}
    for name in ('deepen','contrast'):
        cases=[r for r in rows if r['action']==name]
        rated=[r for r in cases if r['status']=='scored']
        common=[r for r in rated if r['native']['score']==r['candidate']['score']==1]
        out[name]=dict(status=dict(Counter(r['status'] for r in cases)),
            stages={k:sum(bool(r.get('trace7',{}).get(k)) for r in rated)
                    for k in ('proposed','delivered','observed','reviewed')},
            unbound=sum('binding_error' in r for r in rated),
            scores={a:sum(r[a]['score'] for r in rated) for a in ('native','candidate')},
            tokens={a:sum(r[a]['tokens'] for r in rated) for a in ('native','candidate')},
            common=len(common),common_tokens={a:sum(r[a]['tokens'] for r in common)
                                             for a in ('native','candidate')})
    return out
