import pathlib,json,hashlib,collections
R=pathlib.Path(__file__).parent
old=R.parent.parent/'yz-harness-evolution-20261103/activation-test-20261103/results-final'
sources=[('historical',old/x['path']) for x in json.loads((old/'input-manifest.json').read_text(encoding='utf-8'))['inputs'] if x['benchmark']=='osworld']
sources += [('formal' if 'formal-environments' in str(p) else 'prior' if 'prior-attempts' in str(p) else 'pilot',p) for p in (R/'remote').rglob('controller.json')]
rows=[];manifest=[];seen={};duplicates=[]
for group,p in sources:
 raw=p.read_bytes();sha=hashlib.sha256(raw).hexdigest();s=json.loads(raw);ev=s['events']
 if sha in seen:duplicates.append({'path':str(p),'duplicate_of':seen[sha]});continue
 seen[sha]=str(p);manifest.append({'group':group,'path':str(p.resolve()),'sha256':sha,'task':s['taskId']})
 counts=collections.Counter();candidates=[];queues=[]
 for i,e in enumerate(ev):
  counts[e['type']]+=1
  if e['type']!='semantic_replan_queued' or e.get('trigger',{}).get('kind')!='route_window':continue
  # Broad necessary-condition screening only. Pending may persist into later frames.
  end=next((j for j in range(i+1,len(ev)) if ev[j]['type'] in ['semantic_replan_queued','semantic_planner_started','halt'] or ev[j]['type']=='role_applied' and ev[j].get('role')=='planner'),len(ev))
  accepted=[(j,x) for j,x in enumerate(ev[:end]) if x['type']=='role_applied' and x.get('role')=='monitor' and x['step']>=e['step']]
  matches=[]
  for j,x in accepted:
   if not any(f.get('role')=='monitor' and f.get('step')==x['step'] and f.get('verdict')=='progress' and f.get('latest_action',{}).get('outcome')=='effective' for f in s.get('feedback',[])):continue
   # Do not admit an old Monitor before intervening Planner in the same frame.
   if j<i and any(z['type']=='role_applied' and z.get('role')=='planner' for z in ev[j+1:i]):continue
   matches.append(j)
  record={'queue_index':i,'step':e['step'],'end_index':end,'monitor_indices':matches}
  queues.append(record)
  if matches:
   start=max(0,next((j for j in range(i,-1,-1) if ev[j]['type']=='observation'),0))
   record['timeline']=[{'index':j,**{k:x[k] for k in ['type','step','role','stage','trigger','kind','decision','allowed','outcome'] if k in x}} for j,x in enumerate(ev) if start<=j<=min(end+2,len(ev)-1) and x['type'] in ['role_applied','semantic_replan_queued','semantic_planner_started','verification_requested','completion_candidate_recorded','completion_requested','critic_control_released','gui_memory_disputed','route_execution_reviewed','loop_candidate','role_unavailable','hld_gui_verdict']]
   candidates.append(record)
 rows.append({'group':group,'task':s['taskId'],'path':str(p.resolve()),'sha256':sha,'steps':s['step'],'transitions':len(s.get('transitions',[])), 'feedback_rows':len(s.get('feedback',[])), 'queue_count':len(queues),'broad_candidate_count':len(candidates),'native_continuations':counts['productive_route_continued'],'planner_applied':sum(e['type']=='role_applied' and e.get('role')=='planner' and e.get('stage')!='contract' for e in ev),'queues':queues,'candidates':candidates})
summary={}
for g in sorted(set(x['group'] for x in rows)):
 rr=[x for x in rows if x['group']==g]
 summary[g]={'attempts':len(rr),'tasks':len(set(x['task'] for x in rr)),**{k:sum(x[k] for x in rr) for k in ['steps','transitions','queue_count','broad_candidate_count','native_continuations','planner_applied']},'tasks_with_queue':len(set(x['task'] for x in rr if x['queue_count'])),'tasks_with_candidate':len(set(x['task'] for x in rr if x['broad_candidate_count']))}
result={'summary':summary,'duplicates':duplicates,'rows':rows,'method':'Necessary-condition screening of ordered events; terminal state is never substituted for historical runtime state. Candidates require exact cuts for full eligibility. Queue windows may span multiple observations.','model_calls':0,'gui_actions':0}
(R/'audit.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
(R/'input-manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
print(json.dumps(summary,indent=2));print('duplicates',len(duplicates))
for r in rows:
 for c in r['candidates']:print(r['group'],r['task'],c['step'],json.dumps(c['timeline'],ensure_ascii=False))
