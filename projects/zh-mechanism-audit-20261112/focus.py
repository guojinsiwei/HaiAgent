exec((__import__('pathlib').Path(__file__).parent/'analyze.py').read_text().split('S={}')[0])
O={}
for name,l in D['lanes'].items():
 reg=l['registry']['registry.json'];v=reg['versions'][reg['active_version_id']];init=l['initial']['graph'];old={n['id']:n for n in init['nodes']};changes=[n for n in v['graph']['nodes'] if old.get(n['id'])!=n]
 print('CHANGES',name,json.dumps(changes,ensure_ascii=False))
 cases=l['cases'];sel=[]
 for c in cases:
  r=c['result'];t=c['trajectory'];ns=t.get('native_state',{});ne=ns.get('events',[]);es=t.get('events',[])
  if name.startswith('A') and r.get('official_score')==0 and r.get('version_id')==reg['active_version_id'] and sum(e.get('type')=='completion_candidate_recorded' for e in ne)>0 and len(sel)<2:sel.append(c)
  if name=='B/osworld_verified' and (r['task_id'].startswith(('045bf3ff','9f3f70fc','3720f614')) or 'role failure requires native error' in str(r.get('error'))):sel.append(c)
  if name=='B/webarena_verified' and (r['task_id'] in ['29','215','123'] or 'role result differs' in str(r.get('error'))):sel.append(c)
 for c in sel:
  r=c['result'];t=c['trajectory'];ns=t.get('native_state',{});ne=ns.get('events',[]);es=t.get('events',[])
  print('FOCUS',name,r['task_id'],r.get('official_score'),'NATIVE',ns.keys())
  print('TAIL',json.dumps([e for e in ne if e.get('type') in ['main_workflow_role_skipped','main_workflow_branch','main_workflow_aborted','completion_candidate_recorded','main_workflow_operation_completed','hld_gui_verdict','independent_task_audit','role_unavailable','verification_check_review','completion_review','critic_control_released','acceptance_checklist_frozen']][-13:],ensure_ascii=False)[:11000])
  if name.startswith('B'):
   print('ROLETAIL',json.dumps([e for e in es if e.get('event') in ['role_output','role_protocol_rejected','main_workflow_host_result']][-9:],ensure_ascii=False)[:16000])
  O[name+'/'+r['task_id']]={'result':r,'trajectory':t,'grade':c.get('grade',{})}
 for cn,c in reg['candidates'].items():
  if c.get('status')=='published':
   print('PUBLICATION',name,c['version']['version_id'][:18],c.keys())
   for p in c.get('fragment_progress',{}).get('pairs',[]):print('PAIR',p['task_id'],'source',p['candidate'].get('source_task_id'),'calls',p['candidate'].get('actual_requests'),'actions',p['candidate'].get('actions'))
(R/'focus.json').write_text(json.dumps(O,ensure_ascii=False,indent=2),encoding='utf8')
