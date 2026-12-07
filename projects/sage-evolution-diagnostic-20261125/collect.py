from pathlib import Path
import json,hashlib,time
b=Path('/data/share/lizh639/sage-evolution-diagnostic-20261125');out={}
ledger=Path('/data/share/lizh639/sage-frozen-extension30-20261125/billing.jsonl')
rows=[json.loads(l) for l in ledger.read_text().splitlines()]
for arm in ['v4','v5','v6']:
 r=b/arm;d={}
 for n in ['diagnostic-status','candidate-roundtrip','review','offline-checks','training-inputs']:
  p=r/(n+'.json')
  if p.exists():d[n]=json.loads(p.read_text())
 p=r/'search'/arm/'round-00'/'proposal-reply.json'
 if p.exists():
  q=json.loads(p.read_text());d['proposal_usage']={k:q.get(k) for k in ['input_tokens','output_tokens','finish','model']}
 d['attempts']=[]
 for p in (r/'validation').glob('*/*/result.json'):
  v=json.loads(p.read_text());g=json.loads((p.parent/'grade.json').read_text())
  events=[json.loads(l) for l in (p.parent/'events.jsonl').read_text().splitlines()]
  local=[e for e in events if e['event']=='request' and e.get('state',{}).get('_local_operation')]
  replies={e['number']:e for e in events if e['event']=='reply'}
  d['attempts'].append(dict(path=str(p.parent),label=p.parent.parent.name,result_status=v['status'],grade_status=g['status'],score=g.get('score'),cleaned=g.get('wz7_cleanup_verified'),project_calls=v['project_calls'],project_tokens=v['project_tokens'],repair_calls=v.get('repair_calls'),repair_input_tokens=v.get('repair_input_tokens'),repair_output_tokens=v.get('repair_output_tokens'),gui=sum(e['event']=='gui_receipt' for e in events),role_calls=v.get('role_calls'),policy_role_activity={role:{str(active):sum(e['event']=='policy_node' and e.get('role')==role and e.get('active') is active for e in events) for active in [True,False]} for role in ['converter','planner','monitor','solver','critic']},activations={k:sum(e['event']==k for e in events) for k in ['policy_node','local_node','local_operation','goal_revision']},goal_revisions=[{k:e.get(k) for k in ['role','operations','changed','created','merged']} for e in events if e['event']=='goal_revision'],local_errors=[{k:e.get(k) for k in ['role','operation','detail']} for e in events if e['event']=='local_operation_error'],local_requests=[dict(number=e['number'],role=e['role'],operation=e['state']['_local_operation'],input_tokens=replies.get(e['number'],{}).get('input_tokens'),output_tokens=replies.get(e['number'],{}).get('output_tokens')) for e in local]))
 bills=[e for e in rows if e.get('category','').startswith(arm+'.'+arm+'.')]
 final={e['id']:e for e in bills}
 d['billing']=dict(records=len(bills),requests=len(final),unresolved=[k for k,v in final.items() if v['status']!='settled'],settled_tokens=sum(e.get('tokens',0) for e in final.values() if e['status']=='settled'),categories=sorted(set(e['category'] for e in bills)))
 source=Path(json.loads((r/'SOURCE.json').read_text())['source'])
 d['source_hashes_match']=all(hashlib.sha256(p.read_bytes()).hexdigest()==hashlib.sha256((source/'src'/p.relative_to(r/'src')).read_bytes()).hexdigest() for p in (r/'src').rglob('*.py'))
 out[arm]=d
(b/'SUMMARY.json').write_text(json.dumps(out,indent=2,ensure_ascii=False))
print(json.dumps(out,ensure_ascii=False))
