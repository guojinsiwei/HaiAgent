import json,pathlib,collections,hashlib
R=pathlib.Path(__file__).parent
a=json.loads((R/'audit.json').read_text(encoding='utf-8'));out=[]
for r in a['rows']:
 s=json.loads(pathlib.Path(r['path']).read_text(encoding='utf-8'));ev=s['events']
 for c in r['candidates']:
  checks=[]
  for mi in c['monitor_indices']:
   at=max(mi,c['queue_index']);prefix=ev[:at+1];errors={};last_plan=-1;loop=None
   for i,e in enumerate(prefix):
    if e['type']=='role_unavailable':
     errors[e['role']]=i
     if e['role']=='planner':last_plan=e['step']
    if e['type']=='role_applied':
     errors.pop(e['role'],None)
     if e['role']=='planner':last_plan=e['step']
    if e['type']=='loop_candidate':loop={'index':i,'step':e['step']}
   release=next((i for i in range(at,-1,-1) if ev[i]['type']=='critic_control_released' and ev[i]['step']==ev[at]['step']),None)
   disputes=[i for i in range(mi-5,mi) if i>=0 and ev[i]['type']=='gui_memory_disputed']
   if release is not None:reason='critic_recovery_same_frame';proof={'event_index':release,'kind':ev[release]['kind']}
   elif errors:reason='active_role_error';proof={'error_events':errors}
   elif loop and loop['step']>=last_plan:reason='loop_unresolved';proof={'loop':loop,'last_plan_step':last_plan}
   elif disputes and ev[c['end_index']]['type']=='semantic_replan_queued' and ev[c['end_index']]['trigger']['kind']=='memory_contradiction':reason='memory_contradiction_priority';proof={'dispute_events':disputes,'next_queue_index':c['end_index']}
   else:reason='unresolved_requires_exact_cut';proof={}
   checks.append({'monitor_index':mi,'assessment_index':at,'reason':reason,'proof':proof})
  out.append({'group':r['group'],'task':r['task'],'queue_step':c['step'],'queue_index':c['queue_index'],'checks':checks})
summary=collections.Counter(x['checks'][0]['reason'] for x in out)
assert all(x['reason']!='unresolved_requires_exact_cut' for r in out for x in r['checks'])
policy=R.parent/'yz_source/src/evolution-policy.mjs'
(R/'classified.json').write_text(json.dumps({'rows':out,'first_blocker_counts':summary,'policy_sha256':hashlib.sha256(policy.read_bytes()).hexdigest(),'scope':'Event-evidenced necessary-condition exclusions, not exact controller replay or full-run A/B.'},indent=2),encoding='utf-8')
print(json.dumps(summary));print('candidate_windows',len(out),'monitor_checkpoints',sum(len(x['checks']) for x in out))
