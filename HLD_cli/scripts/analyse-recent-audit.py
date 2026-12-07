"""Deterministic audit of every collected receipt; never invokes a model or task."""
from pathlib import Path
from collections import Counter, defaultdict
import hashlib, json, statistics

OUT=Path(__file__).resolve().parents[1]/'verification/recent-trajectory-audit-20261202'
CORPUS=OUT/'corpus'
manifest=json.loads((CORPUS/'manifest.json').read_text(encoding='utf-8'))
errors=[]
def read(p,default=None):
    if not p.exists():return default
    try:return json.loads(p.read_text(encoding='utf-8'))
    except (ValueError,UnicodeError) as e:errors.append({'path':str(p),'error':str(e)});return default
def lines(p):
    if not p.exists():return []
    result=[]
    for n,l in enumerate(p.read_text(encoding='utf-8',errors='replace').splitlines(),1):
        if not l.strip():continue
        try:result.append((n,json.loads(l)))
        except ValueError as e:errors.append({'path':str(p),'line':n,'error':str(e)})
    return result
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def compact(v,n=1000):return str(v)[:n]
def percentile(vals,p):return sorted(vals)[min(len(vals)-1,int((len(vals)-1)*p))] if vals else None

rows=[]
for entry in manifest['trials']:
    trial=CORPUS/entry['relative'];live=trial/'agent/live';events=[]
    for file in sorted((live/'kz').glob('*.jsonl')):
        events.extend(dict(e,_line=n,_file=str(file.relative_to(CORPUS))) for n,e in lines(file))
    events.sort(key=lambda e:(e.get('time',''),e.get('commitSeq',0),e.get('eventIndex',0)))
    states=[read(p,{}) for p in (live/'kz').glob('*.json')]
    state=max(states,key=lambda d:d.get('commitSeq',0)) if states else {}
    full=state.get('full',{});counts=Counter(e.get('event') for e in events)
    source_row=entry.get('row') or {};result=source_row.get('result') or {}
    native_result=read(trial/'result.json',{})
    usage=read(live/'shared-state.json',{}) or result.get('usage',{})
    if not usage:usage=full.get('usage',{})
    reward=result.get('reward')
    if reward is None:
        score=(native_result.get('verifier_result') or {}).get('rewards') or {}
        reward=score.get('reward')
    roles=full.get('usage',{}).get('roles',{})
    outcomes=[e for e in events if e['event']=='outcome' and isinstance(e.get('evidence'),dict)]
    commands=defaultdict(list);observations=defaultdict(list)
    scopes=Counter();same_before_after=0
    for e in outcomes:
        r=e.get('evidence') or {};commands[(r.get('tool'),r.get('command'))].append(e)
        observations[(r.get('tool'),r.get('command'),digest([r.get('stdout'),r.get('stderr'),r.get('exitCode'),r.get('complete')]))].append(e)
        scope=r.get('after','');scopes[scope if not scope.startswith('sha256:') else 'sha256:known']+=1
        same_before_after+=int(scope.startswith('sha256:') and scope==r.get('before'))
    frequent=[]
    for (tool,command),group in sorted(commands.items(),key=lambda x:-len(x[1]))[:10]:
        sigs=Counter(digest([e['evidence'].get('stdout'),e['evidence'].get('stderr'),e['evidence'].get('exitCode'),e['evidence'].get('complete')]) for e in group)
        frequent.append({'tool':tool,'command':command,'count':len(group),'max_identical_return_count':max(sigs.values()),
          'first_id':group[0]['evidence'].get('id'),'last_id':group[-1]['evidence'].get('id'),
          'source':group[0]['_file'],'first_line':group[0]['_line'],'last_line':group[-1]['_line'],
          'first_scope':group[0]['evidence'].get('after'),'last_scope':group[-1]['evidence'].get('after')})
    # Consecutive refers to native outcomes, with role calls allowed between them.
    longest=0;run=0;last=None
    for e in outcomes:
        r=e['evidence'];key=(r.get('tool'),r.get('command'),digest([r.get('stdout'),r.get('stderr'),r.get('exitCode'),r.get('complete')]))
        run=run+1 if key==last else 1;last=key;longest=max(longest,run)
    route_triggers=Counter((e.get('trigger') or {}).get('kind') for e in events if e['event']=='semantic_replan_queued')
    failures=Counter(str(e.get('error',e.get('reason'))) for e in events if e['event']=='semantic_plan_failed')
    reviews=[{k:e.get(k) for k in ['event','time','hostSeq','complete','reason','error','cached','accepted','missing_steps','_file','_line'] if k in e} for e in events if e['event'] in ['cli_critic_review','critic_review','critic_unavailable','completion_review_deferred','completion_recovery_queued']]
    role_sizes=defaultdict(list)
    for e in events:
        if e['event']=='role_request':role_sizes[e.get('role')].append(len(json.dumps(e.get('payload'),ensure_ascii=False)))
    dsh=lines(live/'dsh.jsonl')
    solver_usages=[d.get('usage',{}) for _,d in dsh if d.get('type')=='status' and d.get('phase')=='step_end' and d.get('usage')]
    context_tokens=[u.get('inputTokens',0)+u.get('cacheReadTokens',0)+u.get('cacheWriteTokens',0) for u in solver_usages]
    requests=[];pending=[];max_pending=0
    for line,e in lines(live/'shared.jsonl'):
        if e.get('event')=='request':
            pending.append(e);max_pending=max(max_pending,len(pending))
        elif e.get('event')=='request_end':
            start=pending.pop(0) if pending else {}
            u=e.get('usage') or {}
            requests.append({'number':start.get('number'),'role':start.get('role'),'time':e.get('time'),
              'line':line,'completed':e.get('completed'),'usage':u,
              'context':sum(u.get(k,0) for k in ['inputTokens','cacheReadTokens','cacheWriteTokens'])})
    role_usage={}
    for role in {q['role'] for q in requests}:
        qs=[q for q in requests if q['role']==role];cs=[q['context'] for q in qs if q['usage']]
        role_usage[str(role)]={'n':len(qs),'known':sum(bool(q['usage']) for q in qs),
          'tokens':sum(sum(q['usage'].get(k,0) for k in ['inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens']) for q in qs),
          'median_context':statistics.median(cs) if cs else None,'max_context':max(cs) if cs else None}
    dsh_calls=[d for _,d in dsh if d.get('type')=='tool_call']
    stopped=read(live/'budget-stop.json',{})
    total=sum(usage.get(k,0) for k in ['inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens'])
    row={'campaign':entry['campaign'],'task':entry['task'],'kind':entry['kind'],'arm':source_row.get('arm'),
      'relative':entry['relative'],'remote_trial':entry['trial'],'state':source_row.get('state'),
      'reward':reward,'requests':usage.get('requests',0),'tools':usage.get('tools',0),'usage':usage,'tokens':total,
      'roles':roles,'event_count':len(events),'event_counts':dict(counts),'native_outcomes':len(outcomes),
      'outcome_without_evidence':counts['outcome']-len(outcomes),
      'distinct_commands':len(commands),'repeated_command_executions':sum(len(v)-1 for v in commands.values()),
      'repeated_identical_return_executions':sum(len(v)-1 for v in observations.values()),
      'longest_identical_outcome_run':longest,'frequent_commands':frequent,'scopes':dict(scopes),
      'same_known_scope_outcomes':same_before_after,'planner_failures':dict(failures),'replan_triggers':dict(route_triggers),
      'reviews':reviews,'completion':full.get('completion',{}),'delivery':full.get('delivery',{}),
      'role_payload_chars':{k:{'n':len(v),'median':statistics.median(v),'max':max(v)} for k,v in role_sizes.items()},
      'solver_context_tokens':{'n':len(context_tokens),'median':statistics.median(context_tokens) if context_tokens else None,'p90':percentile(context_tokens,.9),'max':max(context_tokens) if context_tokens else None},
      'dsh_tool_calls':len(dsh_calls),'dsh_metadata_calls':dict(Counter(d.get('tool') for d in dsh_calls if str(d.get('tool')).startswith('kz_'))),
      'last_dsh_text':[d.get('text') for _,d in dsh if d.get('type') in ['final','text']][-3:],
      'provider':read(live/'provider-state.json',{}),'budget_stop':stopped,'wall_limit':read(live/'wall-limit.json',{}),
      'agent_exit':read(live/'agent-exit.json',{}),'native_exception':native_result.get('exception_info'),
      'budget_view':full.get('budgetView'),'event_source_files':entry.get('event_files',[])}
    row.update({'role_usage':role_usage,'shared_max_inflight':max_pending,
      'compaction_output_4096':sum(q['role']=='compaction' and q['usage'].get('outputTokens')==4096 for q in requests),
      'requests_context_above_128k':[q for q in requests if q['context']>128000],
      'sum_request_tokens':sum(v['tokens'] for v in role_usage.values())})
    rows.append(row)

jobs=[r for r in rows if r['kind']=='jobs']
paired=[r for r in jobs if 'paired5' in r['campaign']]
summary={'scope':manifest['scope'],'files':len(manifest['files']),'trial_count':len(rows),
 'counts':dict(Counter(r['kind'] for r in rows)),'event_count':sum(r['event_count'] for r in rows),
 'jobs_event_count':sum(r['event_count'] for r in jobs),'jobs_outcomes':sum(r['native_outcomes'] for r in jobs),
 'jobs_requests':sum(r['requests'] for r in jobs),'parse_errors':errors,
 'jobs_tokens':sum(r['tokens'] for r in jobs),'jobs_unknown_usage':sum(r['usage'].get('unknownUsageRequests',0) for r in jobs),
 'paired':{}}
for arm in ['hld-old','hld-new']:
    group=[r for r in paired if r['arm']==arm]
    summary['paired'][arm]={'n':len(group),'success':sum(r['reward']==1 for r in group),
      'tokens':sum(r['tokens'] for r in group),'requests':sum(r['requests'] for r in group),
      'tools':sum(r['tools'] for r in group),'roles':dict(sum((Counter(r['roles']) for r in group),Counter())),
      'token_components':{k:sum(r['usage'].get(k,0) for r in group) for k in ['inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens']},
      'planner_failures':sum(r['event_counts'].get('semantic_plan_failed',0) for r in group),
      'role_tokens':dict(sum((Counter({k:v['tokens'] for k,v in r['role_usage'].items()}) for r in group),Counter()))}
(OUT/'trial-audit.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
(OUT/'audit-summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(summary,ensure_ascii=False))
for r in jobs:print(json.dumps({k:r[k] for k in ['campaign','arm','task','reward','requests','tokens','native_outcomes','distinct_commands','repeated_identical_return_executions','longest_identical_outcome_run','scopes','planner_failures','replan_triggers','solver_context_tokens']}))
