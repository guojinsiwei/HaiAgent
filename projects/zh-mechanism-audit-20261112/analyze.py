from pathlib import Path
from collections import Counter,defaultdict
import json,gzip,statistics
R=Path(__file__).resolve().parent
D=json.loads(gzip.decompress((R/'evidence.json.gz').read_bytes()))
S={}
for name,l in D['lanes'].items():
 cases=l['cases']; rows=[]
 for c in cases:
  r=c['result'];t=c['trajectory'];es=t.get('events',[]);ns=t.get('native_state',{});ne=ns.get('events',[])
  calls=Counter(e.get('role') for e in es if e.get('event')=='main_workflow_model_call')
  roles=Counter(str(e.get('role'))+'/'+str(e.get('stage')) for e in es if e.get('event')=='role_output')
  recover=Counter(e.get('kind') for e in es if e.get('event')=='control_recovery')
  errors=Counter(e.get('reason') for e in es if e.get('event') in ['role_protocol_rejected','solver_protocol_rejected','policy_review_rejected'])
  events=Counter(e.get('type') for e in ne)
  outputs=[e for e in es if e.get('event')=='solver_output']
  row={**r,'instruction':t.get('instruction','')[:900],'roles':dict(calls),'role_stages':dict(roles),'recovery':dict(recover),'protocol_errors':dict(errors),'native_events':dict(events),'critic_state':ns.get('verification'), 'last_solver':outputs[-1].get('output','') if outputs else '', 'transitions':len(t.get('transitions',[]))}
  rows.append(row)
 reg=l['registry'].get('registry.json',{})
 ver=reg.get('versions',{})
 valid=[r for r in rows if r.get('status')=='completed' and isinstance(r.get('official_score'),(int,float)) and not r.get('error')]
 zero=[r for r in valid if r['official_score']==0]
 summ={'n':len(rows),'valid':len(valid),'success':sum(r['official_score']==1 for r in valid),'partial':sum(0<r['official_score']<1 for r in valid),'zero':len(zero),'nonvalid':len(rows)-len(valid),'stop_zero':dict(Counter(r.get('stop_reason') for r in zero)),'stop_all':dict(Counter(r.get('stop_reason') for r in rows)),'errors':dict(Counter(r.get('error') for r in rows if r.get('error'))),'roles_total':dict(sum((Counter(r['roles']) for r in rows),Counter())),'role_stages':dict(sum((Counter(r['role_stages']) for r in rows),Counter())),'recovery_total':dict(sum((Counter(r['recovery']) for r in rows),Counter())),'native_events':dict(sum((Counter(r['native_events']) for r in rows),Counter())),'mean_valid_requests':statistics.mean(r.get('model_requests',0) for r in valid),'mean_valid_seconds':statistics.mean(r.get('effective_seconds',0) for r in valid),'mean_valid_actions':statistics.mean(r.get('gui_actions',0) for r in valid),'versions':len(ver),'candidate_status':dict(Counter(c.get('status') for c in reg.get('candidates',{}).values())),'active_version':reg.get('active_version_id'),'graphs':{k:v['graph'] for k,v in ver.items()},'rows':rows}
 S[name]=summ
(R/'analysis.json').write_text(json.dumps(S,ensure_ascii=False,indent=2),encoding='utf8')
for name,s in S.items():
 print(name,json.dumps({k:v for k,v in s.items() if k not in ['rows','graphs','native_events']},ensure_ascii=False))
for f,txt in D['sources'].items():
 p=R/'source-v4'/f;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(txt,encoding='utf8')
