"""Read only, run via ssh from the R5.1 experiment root. Export aggregate data only."""
import json
from pathlib import Path
from collections import Counter
from datetime import datetime


def read(path):
    return json.loads(path.read_text())


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def epoch(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()


def extract(root, row):
    t = row['task']
    p = root / 'runs' / t / 'delta' / 'audit'
    (journal,) = (p/'kz').glob('*.jsonl')
    ev = rows(journal)
    money = rows(p/'provider-events.jsonl')
    paid = {e['lease']:e for e in money if e['event']=='settlement_accepted'}
    calls = [e for e in money if e['event']=='request']
    admitted = [e for e in ev if e['event']=='request_admitted']
    assert not row['ledger_issues'] and not row['journal_issues']
    assert len(calls)==len(paid)==row['requests']==row['settled']
    assert [x['role'] for x in calls if x['attempt']==0]==[x['role'] for x in admitted], t
    assert sum(e['tokens'] for e in paid.values())==row['tokens']
    official = {}
    if row['score'] is not None:
        official = read(p/'official.json')
        assert official['score']==row['score']
    def timeline(tag):
        return [e for e in ev if e['event']==tag]
    def first(events):
        return min((epoch(e['time']) for e in events),default=float('inf'))
    intent = first(timeline('completion_intent'))
    edit = first(e for e in timeline('tool_admitted') if e['name'] in ('edit','write'))
    recommend = first(timeline('r5_recommendation'))
    update = first(timeline('r5_policy_update'))
    planner = [e for e in calls if e['role']=='semantic_planner' and e['attempt']==0]
    second_planner = planner[1]['time'] if len(planner)>1 else float('inf')
    idx = 0
    timeline_calls = []
    for c in calls:
        if c['attempt']==0:
            idx += 1
        when = epoch(admitted[idx-1]['time'])
        token = paid[c['lease']]['tokens']
        timeline_calls.append(dict(role=c['role'], tokens=token, retry=c['attempt'],
            phase='completion' if when>=intent else 'post_edit' if when>=edit else 'pre_edit',
            after_recommendation=when>=recommend, after_update=when>=update,
            from_second_planner=c['time']>=second_planner))
    def stats(subset):
        return {'requests':sum(1 for c in timeline_calls if subset(c)),
                'tokens':sum(c['tokens'] for c in timeline_calls if subset(c))}
    phases = {k:stats(lambda c:c['phase']==k) for k in ('pre_edit','post_edit','completion')}
    phases.update({k:stats(lambda c:c[k]) for k in ('after_recommendation','after_update','from_second_planner','retry')})
    verdicts = [e['verdict'] for e in timeline('critic_review')]
    checks = [len(e['plan'].get('checks',[])) for e in timeline('critic_plan_registered')]
    policy = [{k:e[k] for k in ('event','revision','route','reason','context','action','adopted','advanced','reward') if k in e}
              for e in ev if e['event'] in ('r5_selection','r5_recommendation','r5_executed','r5_policy_update','r5_review_advanced')]
    route_trace = []
    for e in ev:
        if e['event'] in ('semantic_route_selected','semantic_route_switched'):
            route_trace.append(dict(event=e['event'],src=e['from'],dst=e['to'],
                                    trigger=e['trigger'].get('kind'),
                                    requests=sum(c['time']<epoch(e['time']) for c in calls)))
    verdict_counts = Counter(g.get('status') for v in verdicts for g in v.get('gap_updates',[]))
    return dict(score=row['score'],tokens=row['tokens'],requests=row['requests'],usage=row['usage'],
                roles=row['roles'],version=row['versions'],phases=phases,policy=policy,checks=checks,
                critic_verdicts=[v['decision'] for v in verdicts],gap_updates=verdict_counts,
                last_critic_accepted=row['last_critic_accepted'],last_completion=row['last_completion'],
                official_tests=official.get('tests'),route_trace=route_trace,
                post_intent_tools=Counter(e['name'] for e in timeline('tool_admitted') if epoch(e['time'])>=intent),
                tools=Counter(e['name'] for e in timeline('tool_admitted')),
                intents=len(timeline('completion_intent')),solver_by_phase={
                    k:stats(lambda c:c['phase']==k and c['role']=='solver')
                    for k in ('pre_edit','post_edit','completion')})


def main():
    out={}
    for ver,experiment,source in [
        ('r5','ded2758f4a79a3c3631e8f504bf47da3aed2bf58c340d10d8011108c7510d5b7','4e7301367a56077ac6e582c487d2195702e47a6251c28871eb954cb84651a72d'),
        ('r51','cf948b2cf2180056c1b6ab532b3fe42c6950f915ca3da5b2fb65e2e672ba2f10','398c0d16a84a232739d6fdb31d6f0c918482d2d99d1795c560dde3a4dcdccff6')]:
        root=Path('../swev-delta-'+ver+'-20261215')
        protocol=read(root/'protocol.json')
        assert protocol['experiment']==experiment
        data=read(root/'summary.json')
        tasks={}
        for row in data['rows']:
            assert row['experiment']==experiment and row['source']==source
            assert row['task'] not in tasks
            tasks[row['task']]=extract(root,row)
        out[ver]=dict(experiment=experiment,source=source,tasks=tasks)
    assert len(out['r5']['tasks'])==12 and out['r5']['tasks'].keys()==out['r51']['tasks'].keys()
    print(json.dumps(out, indent=2, sort_keys=True))


if __name__=='__main__':
    main()
