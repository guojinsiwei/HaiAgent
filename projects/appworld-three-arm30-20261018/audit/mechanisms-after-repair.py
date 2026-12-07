from pathlib import Path
import json,collections,datetime
R=Path(__file__).resolve().parents[1];O=R/'audit/mechanisms-after-repair-20261019';O.mkdir(exist_ok=True)
def read(p):return json.loads(p.read_text())
def lines(p):return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]
def count(rows,key):return dict(collections.Counter(key(x) for x in rows))
def describe(d):
 s=read(d/'summary.json');files=list((d/'audit/kz').glob('*.json'))
 if not files:return None
 st=read(files[0]);f=st['full'];pol=st['state'];ev=lines(next((d/'audit/kz').glob('*.jsonl')))
 c=collections.Counter(x['event'] for x in ev);p=f.get('semanticPlanner',{})
 receipts={r.get('evidence_id'):r for e in ev if e['event']=='critic_review' for r in e.get('receipts',[])}
 planner_responses=[]
 for i,e in enumerate(ev):
  if e['event']=='role_response' and e.get('role')=='semantic_planner':
   try:
    v=json.loads(e['output']);planner_responses.append({'line':i+1,'keys':list(v),'top_evidence':v.get('evidence_ids'),'reason_type':type(v.get('reason')).__name__,'route_ids':[x.get('id') for x in v.get('new_routes',v.get('routes',[]))]})
   except Exception:planner_responses.append({'line':i+1,'parse_failed':True})
 sub=f.get('subgoals',{}).get('items',[])
 if isinstance(sub,dict):sub=list(sub.values())
 result={'job':d.name,'task':s['task'],'official_pass':s['official_success'],'tests':[s['passed_tests'],s['total_tests']],
 'requests':f['usage']['requests'],'roles':f['usage']['roles'],'events':dict(c),
 'planner':{'calls':p.get('calls',0),'accepted':c['semantic_plan_accepted'],'phase':p.get('phase'),'generated':p.get('totalGenerated',0),'visited':p.get('totalVisited',0),'switches':p.get('switches',0),'bound_actions':c['semantic_route_action'],'errors':count([x for x in ev if x['event']=='semantic_plan_failed'],lambda x:x.get('error')),'response_shapes':planner_responses},
 'monitor_verdicts':count([x for x in ev if x['event']=='monitor_review'],lambda x:x['review'].get('verdict')),
 'advisor_triggers':count([x for x in ev if x['event']=='advisor_trigger'],lambda x:x.get('trigger')),
 'role_errors':count([x for x in ev if x['event'].endswith('_unavailable')],lambda x:x['event']+':'+str(x.get('error',x.get('reason')))),
 'memory':{'items':len(f.get('memory',{}).get('items',[])),'effects':f.get('memoryEffects',{}).get('stats',{}),'pending_outcomes':len(f.get('memoryEffects',{}).get('pending',{}))},
 'context':{'facts':len(f.get('structured',{}).get('facts',[])),'refreshes':c['context_refreshed']},
 'subgoals':count(sub,lambda x:x.get('status')),
 'exploration':{'counters':pol.get('counters',{}),'episodes':pol.get('episode'),'experiments':len(pol.get('experiments',[])),'trigger_events':pol.get('trigger',{}).get('events',[])},
 'critic':{'status':f.get('completion',{}).get('status'),'rounds':f.get('critic',{}).get('rounds'),'decision':f.get('critic',{}).get('decision'),'accepted':sum(x.get('accepted') is True for x in ev if x['event']=='critic_review'),'receipts':len(receipts),'receipt_validity':count(receipts.values(),lambda x:x.get('evidence_validity')),'receipt_passed':sum(x.get('passed') is True for x in receipts.values()),'gaps':count(f.get('completion',{}).get('gaps',[]),lambda x:x.get('status')),'protocol_errors':[x.get('errors') for x in ev if x['event']=='critic_protocol_error'],'stopped_no_progress':c['completion_incomplete']>0},
 'event_file':str(next((d/'audit/kz').glob('*.jsonl')))}
 return result

out={'asof':datetime.datetime.now(datetime.timezone.utc).isoformat(),'groups':{}}
for arm in ['hld','kzdsh-new']:
 candidates=[d for d in (R/'jobs').glob(arm+'--*--mechanism2*') if (d/'summary.json').exists()]
 latest={}
 for d in candidates:
  s=read(d/'summary.json')
  if s['task'] not in latest or s['ended']>read(latest[s['task']]/'summary.json')['ended']:latest[s['task']]=d
 rows=[describe(d) for d in latest.values()];old=[describe(R/'jobs'/(arm+'--'+x['task'])) for x in rows]
 def aggregate(rs):
  events=collections.Counter();roles=collections.Counter();errors=collections.Counter();phases=collections.Counter();effects=collections.Counter();critic=collections.Counter();verdicts=collections.Counter()
  for x in rs:
   events.update(x['events']);roles.update(x['roles']);errors.update(x['planner']['errors']);phases[x['planner']['phase']]+=1;effects.update(x['memory']['effects']);verdicts.update(x['monitor_verdicts'])
   critic[x['critic']['status']]+=1
  return {'tasks':len(rs),'official_passes':sum(x['official_pass'] for x in rs),'requests':sum(x['requests'] for x in rs),'roles':dict(roles),'events':dict(events),'planner_errors':dict(errors),'planner_phases':dict(phases),'tasks_with_plans':sum(x['planner']['accepted']>0 for x in rs),'tasks_with_switches':sum(x['planner']['switches']>0 for x in rs),'route_switches':sum(x['planner']['switches'] for x in rs),'memories':sum(x['memory']['items'] for x in rs),'memory_effects':dict(effects),'memory_pending_outcomes':sum(x['memory']['pending_outcomes'] for x in rs),'measured_experiments':sum(x['exploration']['experiments'] for x in rs),'monitor_verdicts':dict(verdicts),'critic_statuses':dict(critic),'critic_accepts':sum(x['critic']['accepted'] for x in rs),'critic_receipts':sum(x['critic']['receipts'] for x in rs),'critic_clean_pass_receipts':sum(x['critic']['receipt_passed'] for x in rs)}
 out['groups'][arm]={'latest':rows,'matched_before':old,'aggregate':aggregate(rows),'before_aggregate':aggregate(old),'all_repair_attempt_count':len(candidates)}

recuris=[]
for d in (R/'jobs').glob('recuris--*--mechanism4'):
 s=read(d/'summary.json') if (d/'summary.json').exists() else read(d/'health.json');st=read(d/'audit/recuris/state.json');ev=lines(d/'audit/recuris/events.jsonl')
 commits=[x for x in ev if x['event']=='working_commit'];verified=[x for x in commits if x.get('receipt',{}).get('kind')=='verification']
 recuris.append({'job':d.name,'official_pass':s.get('official_success'),'tests':[s.get('passed_tests'),s.get('total_tests')],'state':s['state'],'algorithm_status':st.get('status'),'faults':st.get('faults'),'roles':st.get('usage',{}).get('roles'),'events':dict(collections.Counter(x['event'] for x in ev)),'verification_receipts':len(verified),'successful_receipts':sum(x['receipt'].get('completed') and x['receipt'].get('exit_code')==0 for x in verified),'accepted_done':sum(v.get('accepted') is True and v.get('requested_status')=='done' for x in commits for v in x.get('decisions',[])),'goals':count(st.get('panel',{}).get('working_memory',[]),lambda x:x.get('status'))})
out['recuris']=recuris
(O/'stats.json').write_text(json.dumps(out,ensure_ascii=False,indent=2))
print(json.dumps({'groups':{a:{'after':g['aggregate'],'before':g['before_aggregate']} for a,g in out['groups'].items()},'recuris':recuris},ensure_ascii=False,indent=2))
