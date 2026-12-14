"""Export paired decisions. --prefixes also validates and emits native timing history."""
from pathlib import Path
from collections import Counter
import hashlib
import json
import re
import sys

BASE = Path('/mnt/data3/surf3')
FORK = 'tb2-delta2-route-fork-20261213'
TASKS = {
    'tune-mjcf': [FORK+'-r2'],
    'pytorch-model-recovery': [FORK+'-shared-control-e13'],
    **{task:[FORK+'-heldout8', FORK+'-heldout8-repair-counts'] for task in
       'portfolio-optimization compile-compcert mailman configure-git-webserver nginx-request-logging pypi-server filter-js-from-html sam-cell-seg'.split()}
}


def read(p):
    return json.loads(p.read_bytes())


def digest(b):
    return hashlib.sha256(b).hexdigest()


def route_hash(route):
    fields = ['hypothesis','mechanism','steps','progress_signal','abandon_when']
    return digest(json.dumps([route.get(k) for k in fields],separators=(',',':'),ensure_ascii=False).encode())


def prefix(live, state, window):
    journals=list((live/'kz').glob('*.jsonl'))
    assert len(journals)==1
    route=None
    actions=set()
    observed=[]
    evidence={}
    checks={}
    history=hashlib.sha256()
    revision=None
    with journals[0].open('rb') as stream:
        for raw in stream:
            history.update(raw)
            e=json.loads(raw)
            kind=e['event']
            if kind=='role_response' and e['role']=='semantic_planner':
                try:
                    response=json.loads(re.sub(r'^\s*```(?:json)?\s*|\s*```\s*$','',e['output'].strip()))
                except ValueError:
                    continue
                for proposed in response.get('new_routes',response.get('routes',[])):
                    if route_hash(proposed)==state['routeHash']:
                        route={k:proposed[k] for k in ('progress_signal','abandon_when','target')}
                        route['id']=state['route']
            if kind in ('semantic_route_selected','semantic_route_switched'):
                revision=e['revision']
                actions,observed,checks=set(),[],{}
            if kind in ('outcome','background_job_evidence') and isinstance(e.get('evidence'),dict):
                evidence[e['evidence']['id']]=e['evidence']
            if revision!=state['revision']:
                continue
            if kind=='semantic_route_action' and e['route_id']==state['route']:
                actions.add(e['callId'])
            if kind=='delta_review_check_observed':
                checks[e['evidenceId']]=e['checks']
            if kind=='semantic_route_observation' and e['route_id']==state['route'] and e['callId'] in actions:
                observed.append(e['evidence_id'])
                if e['evidence_id']==state['eid']:
                    break
        else:
            raise ValueError('Missing verified fork boundary: '+str(live))
    assert route and len(actions)==state['actions'] and observed[-1]==state['eid']
    rows=[{**evidence[i],**({'reviewChecks':checks[i]} if i in checks else {})} for i in observed]
    assert rows[-1]['after']==read(live/'fork-state.json')['scope']
    return dict(route=route,rows=rows,window=window,actionsSinceReview=len(actions),
                unresolvedAction=bool(actions-{evidence[i]['callId'] for i in observed})),history.hexdigest()


def native_prefix(live, state, window):
    """Replay the native journal only through the injected decision, including earlier routes.

    A tool batch may produce several receipts but just one timing decision. An
    urgent replan may suppress timing altogether. Match the actual timing events
    and check every Solver entry at which the native timing gate was available.
    """
    [journal]=(live/'kz').glob('*.jsonl')
    history=hashlib.sha256()
    definitions, evidence, checks = {}, {}, {}
    actions, pending, observed = set(), set(), []
    decisions=[]
    active=proposals=last=None
    revision=seq=solver_entries=monitor_reviews=0
    index=-1
    loaded=queued=False

    def require(condition, why):
        if not condition:
            raise ValueError(f'{state["task"]}/{state["arm"]} at {seq}.{index}: {why}')

    def key():
        return revision,len(actions),observed[-1] if observed else None,bool(pending)

    def snapshot():
        require(active in definitions and actions, 'missing route or actions')
        route={k:definitions[active][k] for k in ('progress_signal','abandon_when','target')}
        route['id']=active
        rows=[{**evidence[i],**({'reviewChecks':checks[i]} if i in checks else {})}
              for i in observed[-64:]]
        return dict(route=route,rows=rows,window=window,actionsSinceReview=len(actions),
                    unresolvedAction=bool(pending))

    with journal.open('rb') as stream:
        for raw in stream:
            history.update(raw)
            e=json.loads(raw)
            kind=e['event']
            cursor=e['commitSeq'],e['eventIndex']
            require(cursor in ((seq+1,0),(seq,index+1)), 'journal gap or duplicate event')
            seq,index=cursor
            if kind=='delta_review_policy_loaded':
                require(e['policyId']=='native' and e['policy'] is None, 'unexpected prefix policy')
                loaded=True
            if kind=='monitor_review':
                monitor_reviews+=1
            if kind=='semantic_planner_started':
                proposals=None
            if kind=='role_response' and e['role']=='semantic_planner':
                proposals=None
                try:
                    response=json.loads(re.sub(r'^\s*```(?:json)?\s*|\s*```\s*$','',e['output'].strip()))
                except ValueError:
                    continue
                if isinstance(response,dict):
                    proposals=response.get('new_routes',response.get('routes'))
            if kind in ('semantic_route_selected','semantic_route_switched','semantic_planner_unavailable'):
                if kind=='semantic_planner_unavailable':
                    require(active==e['active'], 'unknown fallback route')
                else:
                    require(e['revision']==revision+1, 'route revision gap')
                    revision,active=e['revision'],e['to']
                    ids=e.get('proposed_ids',[])
                    if ids:
                        # Protocol 3 may discard a lower-ranked duplicate second proposal.
                        require(e['source']=='planner' and isinstance(proposals,list) and
                                (len(ids)==len(proposals) or (len(ids),len(proposals))==(1,2)),
                                'unmatched planner proposals')
                        for route_id, proposed in zip(ids,proposals):
                            require(route_id not in definitions, 'reused route ID')
                            definitions[route_id]=proposed
                    queued=False
                actions,pending,observed,checks=set(),set(),[],{}
                last=proposals=None
            if kind=='semantic_replan_queued':
                queued=True
            if kind in ('outcome','background_job_evidence') and isinstance(e.get('evidence'),dict):
                row=e['evidence']
                require(row['id'] not in evidence, 'reused receipt')
                evidence[row['id']]=row
            if kind=='semantic_route_action':
                require(active==e['route_id'] and e['callId'] not in actions, 'unknown or duplicate action')
                actions.add(e['callId'])
                pending.add(e['callId'])
            if kind=='semantic_route_observation' and e['callId'] in actions:
                eid=e['evidence_id']
                require(e['route_id']==active and e['callId'] in pending and
                        evidence[eid]['callId']==e['callId'], 'unbound receipt')
                pending.remove(e['callId'])
                observed.append(eid)
            if kind=='delta_review_check_observed':
                require(e['revision']==revision and e['routeId']==active and observed and
                        e['evidenceId']==observed[-1], 'unbound public check')
                checks[e['evidenceId']]=e['checks']
            if kind=='delta_review_timing':
                expected='review' if len(actions)>=window else 'continue'
                require(loaded and e['policyId']=='native' and e['window']==window and
                        e['revision']==revision and e['routeId']==active and
                        e['actionsSinceReview']==len(actions) and e['unresolvedAction'] is bool(pending) and
                        e['action']==e['nativeAction']==expected and e['reason']=='native_window' and
                        last!=key(), 'unreconciled native timing event')
                decisions.append(dict(input=snapshot(),**{k:e[k] for k in
                    ('revision','clock','policyId','action','reason')}))
                last=key()
            if kind=='request_admitted' and e['role']=='solver' and actions and not queued:
                require(last==key(), 'missing native timing decision before Solver')
                solver_entries+=1
            if kind=='paired_fork_decision':
                # fork.mjs overrides evaluateReviewTiming at this checkpoint. The
                # intervention replaces the timing event, so never append it to history.
                require(loaded and last!=key() and active==state['route'] and revision==state['revision']
                        and len(actions)==state['actions'] and observed and observed[-1]==state['eid']
                        and route_hash(definitions[active])==state['routeHash'], 'unmatched fork input')
                require(all(e[k]==state[k] for k in ('task','arm','eid','route','revision','actions',
                        'prefixHash','routeHash','receiptKeys')) and e['scope']==evidence[state['eid']]['after'],
                        'unmatched fork identity')
                coverage=dict(complete=True,decisions=len(decisions),boundaryRevision=revision,
                              boundaryClock=e['clock'],sha256=history.hexdigest(),
                              solverEntries=solver_entries,monitorReviews=monitor_reviews)
                return dict(prefixes=decisions,coverage=coverage,input=snapshot())
    raise ValueError('No paired decision in '+str(journal))


def branch(root, task, arm, pair, prefixes=False):
    original='native' if arm=='continue' else 'fixed'
    [job]=[j for j in read(root/'health.json')['rows'] if j['task']==task and j['arm']==original]
    assert job['state']=='done' and job['engineering_clean'] is True
    [trial]=[p.parent for p in (root/'jobs'/job['job']).glob('*/agent')]
    live=trial/'agent/live'
    start=read(live/'fork-started.json')
    assert all(start[k]==pair[k] for k in ('task','eid','scope','route','revision','actions','prefixHash','routeHash','receiptKeys'))
    assert start['arm']==arm and read(live/'fork-go.json')['matched']
    window=int(re.search(r'^\s*semanticRouteWindow: (\d+)\s*$',(root/'budget-overlay/hld-new/gpt-delta.patch.yml').read_text(),re.M)[1])
    data, prefix_sha=prefix(live,start,window)
    result=read(trial/'result.json')
    score=result['verifier_result']['rewards']['reward']
    assert result['exception_info'] is None and score==float((trial/'verifier/reward.txt').read_text())==job['result']['reward']
    events=[json.loads(line) for line in (live/'provider-events.jsonl').read_bytes().splitlines()]
    requests=[v for v in events if v['event']=='request']
    settlements=[v for v in events if v['event']=='settlement_accepted']
    assert requests and requests[0]['role']==('solver' if arm=='continue' else 'semantic_planner')
    assert len(requests)==len(settlements) and {v['lease'] for v in requests}=={v['lease'] for v in settlements}
    assert len(set(v['lease'] for v in requests))==len(requests) and all(v['tokens']>0 for v in settlements)
    assert {q['requested_model'] for q in requests}=={'gpt-6.2-sol'}
    receipt=dict(reward=score,tokens=sum(v['tokens'] for v in settlements),physical=len(requests),
                 requested='gpt-6.2-sol',returned=sorted({e['returned_model'] for e in events
                    if e['event']=='llm_identity' and e.get('returned_model')}),
                 resultSha256=digest((trial/'result.json').read_bytes()),providerSha256=digest((live/'provider-events.jsonl').read_bytes()),
                 prefixSha256=prefix_sha,trial=str(trial))
    decision=native_prefix(live,start,window) if prefixes else dict(input=data)
    if prefixes:
        identities=[v for v in events if v['event']=='llm_identity']
        assert len(identities)==len(requests) and {v['lease'] for v in requests}=={v['lease'] for v in identities}
        fields=('returned_model','returned_model_status','model_version','model_snapshot','system_fingerprint')
        receipt['identities']=[dict(zip(fields,values),count=count) for values,count in
                               Counter(tuple(v.get(k) for k in fields) for v in identities).items()]
        receipt['endpoints']=sorted({q['endpoint'] for q in requests})
        receipt['roles']=dict(Counter(q['role'] for q in requests))
    return dict(**decision,outcome=receipt)


def main():
    if sys.argv[1:] not in ([],['--prefixes']):
        raise SystemExit('usage: fork-inputs.py [--prefixes]')
    prefixes='--prefixes' in sys.argv
    out=[]
    for task, names in TASKS.items():
        matched=[]
        for name in names:
            p=BASE/name/('fork-pair-'+task+'.json')
            if p.is_file() and read(p).get('matched'):
                matched.append(p)
        if not matched:
            out.append(dict(task=task,excluded='no verified common checkpoint'))
            continue
        assert len(matched)==1,task
        [p]=matched
        pair=read(p)
        arms={arm:branch(p.parent,task,arm,pair,prefixes) for arm in ('continue','review')}
        out.append(dict(task=task,root=str(p.parent),pairSha256=digest(p.read_bytes()),arms=arms))
    json.dump(out,sys.stdout,separators=(',',':'))


if __name__=='__main__':
    main()
