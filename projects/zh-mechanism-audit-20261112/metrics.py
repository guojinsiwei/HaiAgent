exec((__import__('pathlib').Path(__file__).parent/'analyze.py').read_text().split('S={}')[0])
out={}
for name,l in D['lanes'].items():
 cs=l['cases'];vs=[c for c in cs if c['result'].get('status')=='completed' and isinstance(c['result'].get('official_score'),(int,float)) and not c['result'].get('error')]
 ct=Counter();samples=[]
 for c in vs:
  r=c['result'];t=c['trajectory'];ne=t.get('native_state',{}).get('events',[])
  halts=[e.get('reason','') for e in ne if e.get('type')=='halt'];h=halts[-1] if halts else 'missing'
  ct['halt:'+h]+=1
  if r['official_score']==0:ct['zero_halt:'+h]+=1
  if r['official_score']==1:ct['success_halt:'+h]+=1
  if 'webarena' in name and r['official_score']==0:
   for ev in c.get('grade',{}).get('evaluators_results',[]):
    ct['grader:'+ev.get('evaluator_name','?')]+=1
    for ass in (ev.get('assertions') or []):ct['assertion:'+ass.get('assertion_name','?')]+=1
    act=ev.get('actual');ct['answer:'+('missing' if act is None else str(act.get('status')) if isinstance(act,dict) else type(act).__name__)]+=1
  if 'A/' in name and 'webarena' in name and r.get('version_id','').startswith('v-45d1') and any(e.get('type')=='completion_candidate_recorded' for e in ne):samples.append({'id':r['task_id'],'grade':c.get('grade',{}),'instruction':t.get('instruction'),'halt':h,'gui':r.get('gui_actions'),'solver_outputs':[e.get('output') for e in t.get('events',[]) if e.get('event')=='solver_output'][-4:]})
 print(name,dict(ct));print('first keys',cs[0]['result'].keys())
 out[name]={'metrics':dict(ct),'done_cases_latest_Aweb':samples}
for b in ['osworld_verified','webarena_verified']:
 maps=[]
 for a in 'AB':maps.append({c['result']['task_id']:c['result'] for c in D['lanes'][a+'/'+b]['cases'] if c['result'].get('status')=='completed' and isinstance(c['result'].get('official_score'),(int,float)) and not c['result'].get('error')})
 common=set(maps[0])&set(maps[1]);print('PAIRED_COST',b,len(common))
 for a,m in zip('AB',maps):print(a,{k:sum((m[i].get(k) or 0) for i in common)/len(common) for k in ['model_requests','gui_actions','actual_cost_cny','effective_seconds']})
(R/'metrics.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
