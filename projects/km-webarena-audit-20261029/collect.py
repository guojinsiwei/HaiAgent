from pathlib import Path
import json,collections,time
P=Path('/data/share/lizh639');N=P/'suz-planner-evidence100-20261028';O=P/'suz-v05-matched100-20261028'
D=N/'audit/webarena-20261029';D.mkdir(parents=True,exist_ok=True)
def read(p,default=None):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return default if default is not None else {}
def lines(p):
 out=[]
 if p.exists():
  for l in p.read_text().splitlines():
   try:out.append(json.loads(l))
   except ValueError:pass
 return out
jobs=read(N/'jobs.json');new=read(N/'queue-state.json')['rows'];old=read(O/'queue-state.json')['rows'];pairs=[];summaries=[]
for i,j in enumerate(jobs):
 if j['benchmark']!='webarena_verified':continue
 pair=dict(job=i,task=j['task'],old_score=old[str(i)].get('score'),new_score=new[str(i)].get('score'))
 pair['type']='regression' if pair['old_score']==1 and pair['new_score']!=1 else 'gain' if pair['old_score']!=1 and pair['new_score']==1 else 'both_pass' if pair['new_score']==1 else 'both_fail'
 pairs.append(pair)
 for arm,state in [('old',old),('km',new)]:
  root=Path(state[str(i)]['result']).parent;c=read(root/'controller.json');me=lines(root/'mechanisms.jsonl');agent=lines(root/'agent.jsonl');co={e['id']:e for e in lines(root/'cost-ledger.jsonl')};result=read(root/'result.json')
  counts=collections.Counter(e.get('type',e.get('event')) for e in me);roles=collections.Counter(e.get('role') for e in co.values());cost=collections.defaultdict(float)
  for e in co.values():cost[e['role']]+=e['charge_cny']
  verdicts=[e for e in me if e.get('type') in ['hld_gui_verdict','completion_review']]
  checks=[e for e in me if e.get('type')=='verification_requested']
  row={**pair,'arm':arm,'root':str(root),'result':result,'requests':dict(roles),'cost':dict(cost),'mechanisms':dict(counts),
   'contract_author':(c.get('contractVersion') or {}).get('author'),'obligations':len(c.get('obligations',[])),
   'transient_frames':len(c.get('transientFrames',[])),'transient_ocr_nonempty':sum(bool(f.get('ocr_text')) for f in c.get('transientFrames',[])),
   'critic_last_supplied_T': [f for f in c.get('supplied',{}).get('critic',{}).get('frame_ids',[]) if f.startswith('T')],
   'verdict_T_citations':sum('"T' in json.dumps(e) for e in verdicts),'verdicts':len(verdicts),'accepted':any(e.get('accepted') for e in verdicts),
   'protocol_errors':dict(collections.Counter(e.get('role')+':'+str(e.get('reason')) for e in agent if e.get('event')=='role_protocol_rejected'))}
  summaries.append(row)
  if pair['type'] in ['regression','gain']:
   bundle={'summary':row,'intent':read(root/'agent-input.json').get('intent'),'official_eval':read(root/'official-eval.json'),
    'agent_response':read(root/'agent_response.json'),'controller':c,'mechanisms':me,'agent_events':agent,
    'observations':lines(root/'observation-events.jsonl'),'recovery':lines(root/'recovery-events.jsonl'),
    'responses':lines(root/'model-responses.jsonl')}
   (D/(j['task']+'-'+arm+'.json')).write_text(json.dumps(bundle,ensure_ascii=False),encoding='utf-8')
(D/'pairs.json').write_text(json.dumps(pairs,indent=2));(D/'summaries.json').write_text(json.dumps(summaries,indent=2))
print(json.dumps({'pair_counts':dict(collections.Counter(p['type'] for p in pairs)),'bundles':len(list(D.glob('*.json'))),'directory':str(D)}))
for r in summaries:
 if r['type']=='regression':
  print(json.dumps({k:r[k] for k in ['task','arm','requests','cost','accepted','verdicts','transient_frames','verdict_T_citations']}|{'status':r['result'].get('agent_status'),'steps':r['result'].get('executed_batches')}))
