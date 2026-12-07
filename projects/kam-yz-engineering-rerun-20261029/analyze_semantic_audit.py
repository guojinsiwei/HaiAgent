from pathlib import Path
import collections,json,statistics,sys
sys.stdout.reconfigure(encoding='utf-8')
R=Path(__file__).parent/'semantic-audit/yz-semantic-audit-20261030-103405'
def read(path):
    try:return json.loads(path.read_text(encoding='utf-8'))
    except (OSError,ValueError):return {}
def lines(path):
    if not path.exists():return []
    result=[]
    for line in path.read_text(encoding='utf-8').splitlines():
        try:result.append(json.loads(line))
        except ValueError:pass
    return result
def parsed(text):
    if isinstance(text,dict):return text
    try:return json.loads(text.strip().removeprefix('```json').removeprefix('```').removesuffix('```').strip())
    except (ValueError,AttributeError):return {}
def stats(values):
    return dict(n=len(values),median=statistics.median(values),max=max(values),total=sum(values)) if values else {}
rows=[];details={};examples={}
for entry in read(R/'index.json'):
    d=R/entry['local'];c=read(d/'controller.json');ae=lines(d/'agent.jsonl');events=c.get('events',[])
    counts=collections.Counter(e.get('type',e.get('event')) for e in events)
    for event in events:examples.setdefault(event.get('type',event.get('event')),event)
    rejections=collections.Counter((e.get('role','solver'),e.get('reason','')) for e in ae if e.get('event') in ['role_protocol_rejected','solver_protocol_rejected'])
    outcomes=collections.Counter(e.get('verdict') for e in c.get('feedback',[]) if e.get('role')=='monitor')
    route=c.get('routeExecution',{});planner=c.get('planner',{});sem=c.get('semanticTrace',{});memory=c.get('memory',{})
    applied=collections.Counter(e.get('role') for e in events if e.get('type')=='role_applied')
    role_outputs=collections.Counter(e.get('role') for e in ae if e.get('event')=='role_output')
    ready=[e for e in events if e.get('type')=='planner_semantic_readiness']
    goal=collections.Counter(e.get('assessment',{}).get('status') for e in events if e.get('type')=='route_goal_assessed')
    verr=[e for e in events if e.get('type')=='hld_gui_verdict']
    accepted=[e for e in verr if e.get('accepted') is True]
    results=read(d/'result.json');cfg=read(d/'run-config-audit.json')
    selections=[e for e in events if e.get('type') in ['semantic_route_selected','semantic_route_switched','semantic_route_switch_proposed']]
    triggers=collections.Counter(e.get('trigger',{}).get('kind') for e in selections if isinstance(e.get('trigger'),dict))
    contexts=[e for e in events if e.get('type')=='structured_context_supplied']
    solver_input=[e for e in ae if e.get('event')=='structured_solver_input']
    context_omissions=collections.Counter()
    for e in contexts:context_omissions.update((e.get('management') or {}).get('omitted',{}))
    costs=lines(d/'cost-ledger.jsonl');settled=[e for e in costs if e.get('status')=='settled']
    cost=collections.Counter();calls=collections.Counter();tokens=collections.Counter()
    for e in settled:
        role=e.get('role','unknown');calls[role]+=1;cost[role]+=e.get('charge_cny',0);tokens[role]+=(e.get('usage') or {}).get('prompt_tokens',0)
    row={**entry,'instruction':c.get('instruction'),'step':c.get('step'),'has_controller':bool(c),
        'agent_status':results.get('agent_status'),'score':results.get('official_score'),'events':dict(counts),
        'roles_applied':dict(applied),'role_outputs':dict(role_outputs),
        'rejections':[dict(role=k[0],reason=k[1],count=v) for k,v in rejections.most_common()],
        'protocol_rejections':sum(rejections.values()),'monitor_verdicts':dict(outcomes),
        'planner_calls':planner.get('calls',0),'generated_routes':planner.get('totalGenerated',0),
        'visited_routes':planner.get('totalVisited',0),'proposed_switches':planner.get('proposedSwitches',0),
        'implemented_switches':route.get('counts',{}).get('implemented',0),
        'route_counts':route.get('counts',{}),'route_goal_statuses':dict(goal),
        'planner_readiness':dict(total=len(ready),complete=sum(e.get('complete',False) for e in ready),
            max_pending=max([e.get('pending_count',0) for e in ready] or [0])),
        'transitions':len(c.get('transitions',[])),'converted_through':sem.get('lastEvidenceNumber',0),
        'semantic_records_retained':len(sem.get('records',[])),'semantic_segments_created':sem.get('nextSegmentId',1)-1,
        'memories':len(memory.get('items',[])),'memory_effects':len(c.get('memoryEffects',[])),
        'memory_outcomes':len(c.get('memoryOutcomes',[])),'selection_triggers':dict(triggers),
        'verdicts':verr,'verdict_accepts':len(accepted),'context_omissions':dict(context_omissions),
        'cost_by_role':dict(cost),'calls_by_role':dict(calls),'input_tokens_by_role':dict(tokens),
        'config':cfg,'has_v2_contract':any(a.get('contract',{}).get('version')==2 for a in [*route.get('history',[]),route.get('active') or {}])}
    rows.append(row);details[entry['local']]={'controller':c,'agent':ae}

selected={e['selected'] for e in read(R/'cohort.json')}
def summarize(items):
    out=dict(attempts=len(items),with_controller=sum(r['has_controller'] for r in items),
        with_switch=sum(r['implemented_switches']>0 for r in items),with_proposal=sum(r['proposed_switches']>0 for r in items),
        with_memory=sum(r['memories']>0 for r in items),with_memory_action=sum(r['memory_outcomes']>0 for r in items),
        with_v2_contract=sum(r['has_v2_contract'] for r in items),
        official_scored=sum(isinstance(r['score'],(int,float)) for r in items),
        passed=sum(isinstance(r['score'],(int,float)) and r['score']>=1 for r in items),
        accepted_but_zero=sum(r['agent_status']=='visually_accepted' and r['score']==0 for r in items),
        step_stats=stats([r['step'] for r in items if isinstance(r['step'],int)]))
    for field in ['events','roles_applied','role_outputs','route_counts','route_goal_statuses','monitor_verdicts',
                  'selection_triggers','context_omissions','cost_by_role','calls_by_role','input_tokens_by_role']:
        combined=collections.Counter()
        for row in items:combined.update(row[field])
        out[field]=dict(combined)
    for field in ['planner_calls','generated_routes','visited_routes','proposed_switches','implemented_switches','transitions','converted_through','memories','memory_effects','memory_outcomes','protocol_rejections']:
        out[field]=sum(r[field] for r in items)
    out['planner_readiness']={key:sum(r['planner_readiness'][key] for r in items) for key in ['total','complete']}
    rejection=collections.Counter()
    for row in items:
        for e in row['rejections']:rejection[(e['role'],e['reason'])]+=e['count']
    out['rejections']=[dict(role=k[0],reason=k[1],count=v) for k,v in rejection.most_common()]
    return out

groups={'retained_current_cohort':summarize([r for r in rows if r['local'] in selected])}
for release in sorted({r['release'] for r in rows}):
    groups[release]=summarize([r for r in rows if r['release']==release])
latest=[r for r in rows if r['release'] in ['kam-yz-engineering-rerun-20261029','kam-yz-login-repair-20261030']]
groups['latest_selected_current']=summarize([r for r in latest if r['local'] in selected])
for b in ['osworld','webarena_verified']:groups['latest_'+b]=summarize([r for r in latest if r['benchmark']==b])
data={'snapshot_manifest':read(R/'manifest.json'),'groups':groups,'rows':rows,'event_examples':examples}
(R/'analysis.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'analysis':str(R/'analysis.json'),'selected_tasks':len(selected),
    'latest_attempts':len(latest),'latest_controllers':sum(r['has_controller'] for r in latest)},ensure_ascii=False))
