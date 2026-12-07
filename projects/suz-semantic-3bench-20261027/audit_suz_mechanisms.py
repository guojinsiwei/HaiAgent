"""Read-only mechanism audit of frozen completed results; no model calls."""
import collections, importlib.util, json, pathlib, time

P=pathlib.Path('/data/share/lizh639');D=P/'gui-deadline600-20261027'
H=pathlib.Path(json.loads((D/'latest-storage-mechanism-audit.json').read_text())['history'])
spec=importlib.util.spec_from_file_location('queue_inspection',D/'dispatch.py')
q=importlib.util.module_from_spec(spec);spec.loader.exec_module(q)
snapshot=q.read(D/'queue-state.json');jobs=q.read(D/'jobs.json');rows=[]

def lines(p):
    if not p.exists():return
    with p.open(errors='replace') as f:
        for line in f:
            try:yield json.loads(line)
            except ValueError:continue

for i,j in enumerate(jobs):
    done=snapshot['done'].get(str(i),{})
    if j['method']!='suz' or done.get('status')!='completed':continue
    out=q.output(j);result=q.read(out/'result.json');c=q.read(out/'controller.json')
    cfg=q.read(out/'run-config.json');events=c.get('events',[])
    ec=collections.Counter(e.get('type') for e in events)
    roles=collections.Counter();rejects=collections.Counter();derived=collections.Counter()
    role_reject_reasons=collections.Counter();solver_reject_reasons=collections.Counter()
    warning_proposals=0
    for x in lines(out/'agent.jsonl'):
        if x.get('event')=='role_output':roles[x['role']+('/'+str(x['stage']) if x.get('stage') else '')]+=1
        if x.get('event')=='role_protocol_rejected':
            rejects[x.get('role')]+=1;role_reject_reasons[x.get('role','')+': '+x.get('reason','')]+=1
        if x.get('event')=='solver_protocol_rejected':solver_reject_reasons[x.get('reason','')]+=1
        if x.get('event')=='derived_view_sent':derived['overlay' if 'solver-' in x.get('path','') else 'diagnostic_crop']+=1
    ledger={}
    for x in lines(out/'cost-ledger.jsonl'):ledger[x['id']]=x
    calls=collections.Counter();costs=collections.Counter()
    for x in ledger.values():calls[x.get('role','unknown')]+=1;costs[x.get('role','unknown')]+=x.get('charge_cny',0)
    applied=collections.Counter(e.get('role')+('/'+str(e['stage']) if e.get('stage') else '') for e in events if e.get('type')=='role_applied')
    monitor=collections.Counter(x.get('verdict') for x in c.get('feedback',[]) if x.get('role')=='monitor')
    plans=c.get('planner',{});memory=c.get('memory',{});semantic=c.get('semanticTrace',{})
    warning_items=c.get('visualWarnings',{}).get('items',[])
    loops=[e for e in events if e.get('type')=='loop_candidate']
    loop_followups=[]
    for e in loops:
        subsequent=[z for z in events if e['step']<=z.get('step',-1)<=e['step']+4]
        loop_followups.append(dict(step=e['step'],kind=e.get('kind'),planner_diagnosis=any(z['type']=='planner_diagnosis' for z in subsequent),route_switched=any(z['type']=='semantic_route_switched' for z in subsequent),planner_unavailable=any(z['type']=='semantic_planner_unavailable' for z in subsequent)))
    reviews=[e for e in events if e.get('type')=='completion_review']
    accepts=[e for e in reviews if e.get('accepted') or e.get('decision')=='accept']
    audit=[e for e in events if e.get('type')=='independent_task_audit']
    row=dict(job=i,benchmark=j['benchmark'],task=j['task'],directory=str(out),score=result.get('official_score'),agent_status=result.get('agent_status'),steps=result.get('executed_batches'),observations=c.get('step',-1)+1,max_steps=cfg.get('max_steps'),max_seconds=cfg.get('max_seconds'),wall_seconds=result.get('wall_seconds'),has_controller=bool(c),role_calls=dict(calls),role_costs=dict(costs),role_outputs=dict(roles),role_applied=dict(applied),protocol_rejections=dict(rejects),protocol_reasons=dict(role_reject_reasons),solver_protocol_rejections=dict(solver_reject_reasons),role_errors=c.get('roleErrors',[]),event_counts=dict(ec),monitor_verdicts=dict(monitor),planner_calls=plans.get('calls'),planner_switches=plans.get('switches'),planner_pending=plans.get('pending'),planner_last_error=plans.get('lastError'),route_switches=[e for e in events if e.get('type')=='semantic_route_switched'],planner_diagnoses=[e for e in events if e.get('type')=='planner_diagnosis'],loop_followups=loop_followups,memory_items=len(memory.get('items',[])),memory_evicted=memory.get('evicted'),memory_bindings=c.get('memoryEffects',[]),warnings=warning_items,derived_views=dict(derived),final_review=c.get('review'),final_audit=c.get('completionAudit'),critic_reviews=len(reviews),critic_accepts=len(accepts),critic_audits=len(audit),critic_supported_audits=sum(e.get('decision')=='supported' for e in audit),semantic_records=len(semantic.get('records',[])),semantic_segments=len(semantic.get('segments',[])),semantic_pending=max(0,len(c.get('transitions',[]))-semantic.get('lastEvidenceNumber',0)),semantic_final_fresh=(semantic.get('current') or {}).get('frame_id')==c.get('current'),obligations=c.get('obligations'),halted=c.get('halted'))
    rows.append(row)

def summarize(rows):
    summary=dict(tasks=len(rows),passed=sum(r['score']>=1 for r in rows),failed=sum(r['score']<1 for r in rows),controllers=sum(r['has_controller'] for r in rows))
    for key in ['role_calls','role_costs','role_outputs','role_applied','protocol_rejections','protocol_reasons','solver_protocol_rejections','event_counts','monitor_verdicts','derived_views']:
        counter=collections.Counter()
        for r in rows:counter.update(r[key])
        summary[key]=dict(counter)
    summary['stops']=dict(collections.Counter(r['agent_status'] for r in rows))
    summary['configured_max_steps']=dict(collections.Counter(r['max_steps'] for r in rows))
    summary['failed_at_observation_cap']=sum(r['score']<1 and r['max_steps'] and r['observations']>=r['max_steps'] for r in rows)
    summary['cap_tasks']=[r['task'] for r in rows if r['max_steps'] and r['observations']>=r['max_steps']]
    summary['tasks_with_role_errors']=sum(bool(r['role_errors']) for r in rows)
    summary['tasks_with_planner_protocol_rejection']=sum(r['protocol_rejections'].get('planner',0)>0 for r in rows)
    summary['tasks_with_valid_route_switch']=sum(bool(r['route_switches']) for r in rows)
    summary['tasks_with_loop_candidate']=sum(bool(r['loop_followups']) for r in rows)
    summary['tasks_with_monitor_stalled']=sum(r['monitor_verdicts'].get('stalled',0)>0 for r in rows)
    summary['tasks_with_warning']=sum(bool(r['warnings']) for r in rows)
    summary['tasks_with_overlay_sent']=sum(r['derived_views'].get('overlay',0)>0 for r in rows)
    summary['memory_items_retained']=sum(r['memory_items'] for r in rows)
    summary['memory_binding_tasks']=sum(bool(r['memory_bindings']) for r in rows)
    summary['critic_accept_tasks']=sum(r['critic_accepts']>0 for r in rows)
    summary['critic_accept_failed_tasks']=sum(r['critic_accepts']>0 and r['score']<1 for r in rows)
    summary['visually_accepted_failed_tasks']=[r['task'] for r in rows if r['agent_status']=='visually_accepted' and r['score']<1]
    summary['supported_audit_failed_tasks']=sum(r['critic_supported_audits']>0 and r['score']<1 for r in rows)
    return summary

report=dict(time=time.time(),read_only=True,model_calls=0,scope='Only completed selected current-cohort SUZ runs; old attempts excluded',total=summarize(rows),by_benchmark={b:summarize([r for r in rows if r['benchmark']==b]) for b in ['osworld','webarena_verified','androidworld']},tasks=rows)
(H/'suz-mechanism-audit.json').write_text(json.dumps(report,indent=2,ensure_ascii=False))
small={k:v for k,v in report.items() if k not in ['tasks']}
for v in [small['total'],*small['by_benchmark'].values()]:
    for key in ['protocol_reasons','solver_protocol_rejections','event_counts','cap_tasks','visually_accepted_failed_tasks','role_outputs','role_applied']:v.pop(key,None)
(H/'suz-mechanism-summary.json').write_text(json.dumps(small,indent=2,ensure_ascii=False))
print(json.dumps(small,ensure_ascii=False),flush=True)
