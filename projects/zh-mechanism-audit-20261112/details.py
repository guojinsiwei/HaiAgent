exec((__import__('pathlib').Path(__file__).parent/'analyze.py').read_text().split('S={}')[0])
out={}
for name,l in D['lanes'].items():
 reg=l['registry']['registry.json']; rows=[]; retrieval=[]; skipped=Counter();branches=Counter();error=Counter();finish=Counter()
 print('\nLANE',name)
 for c in l['cases']:
  r=c['result'];t=c['trajectory'];ns=t.get('native_state',{});es=t.get('events',[]);ne=ns.get('events',[])
  valid=r.get('status')=='completed' and isinstance(r.get('official_score'),(int,float)) and not r.get('error')
  for e in ne:
   if e.get('type')=='main_workflow_evidence_retrieved':retrieval.append({'task':r['task_id'],**e})
   if e.get('type')=='main_workflow_role_skipped':skipped[str(e.get('role'))+':'+str(e.get('reason'))]+=1
   if e.get('type')=='main_workflow_branch':branches[str(e.get('node_id'))+':'+str(e.get('result',e.get('matched')))]+=1
  for e in es:
   if e.get('event') in ['role_protocol_rejected','solver_protocol_rejected']:error[str(e.get('reason'))]+=1
  terms=[e for e in ne if e.get('type') in ['halt','main_workflow_aborted','main_workflow_terminal']]
  term=';'.join(str(e.get('reason',e.get('mode',e))) for e in terms)
  finish[(valid,r.get('official_score'),term[-160:])]+=1
  grade=c.get('grade',{}); outs=[e.get('output','') for e in es if e.get('event')=='solver_output']
  row={'id':r['task_id'],'score':r.get('official_score'),'valid':valid,'version':r.get('version_id'),'instruction':t.get('instruction','')[:500],'actions':r.get('gui_actions'),'requests':r.get('model_requests'),'cost':r.get('actual_cost_cny'),'term':term,'grade':grade,'native_keys':list(ns) if not rows else [],'last':outs[-1] if outs else ''}
  rows.append(row)
 print('SKIPPED',dict(skipped),'RETRIEVE',len(retrieval),'NONEMPTY',sum(bool(x.get('evidence_ids')) for x in retrieval))
 print('ERRORS',error.most_common(8))
 print('VERSIONS')
 for vid,v in reg['versions'].items():
  rr=[r for r in rows if r['version']==vid]; vv=[r for r in rr if r['valid']]
  print(vid[:16],len(rr),len(vv),sum(r['score']==1 for r in vv),Counter(r['term'] for r in vv).most_common(3))
 print('WRONG_EXAMPLES')
 for r in rows:
  if r['valid'] and r['score']<1 and ('visually_accepted' in r['term'] or 'solver_declared_done' in r['term']):print(json.dumps(r,ensure_ascii=False)[:4000])
 out[name]={'cases':rows,'retrieval':retrieval,'skipped':dict(skipped),'branches':dict(branches),'errors':dict(error),'history':reg.get('history',[])}
 for cn,c in reg['candidates'].items():
  if c.get('status')=='published':
   print('PUBLISHED',cn, json.dumps({k:v for k,v in c.items() if k in ['proposal','parent_version_id','fragment_progress','learning_task_ids','training_task_ids']},ensure_ascii=False)[:3500])
for b in ['osworld_verified','webarena_verified']:
 aa={r['id']:r for r in out['A/'+b]['cases'] if r['valid']};bb={r['id']:r for r in out['B/'+b]['cases'] if r['valid']};common=sorted(set(aa)&set(bb))
 print('PAIRED',b,len(common),'A',sum(aa[k]['score']==1 for k in common),'B',sum(bb[k]['score']==1 for k in common),'discordant',dict(Counter((aa[k]['score']==1,bb[k]['score']==1) for k in common)))
(R/'details.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
