from pathlib import Path
import json,time,hashlib,collections
R=Path('/data/share/lizh639/zhv2-efficiency-pilot-20261110')
def read(p):return json.loads(p.read_text())
def usage(directory):
 directory=Path(directory);calls={};wire=[]
 if (directory/'cost-ledger.jsonl').exists():
  for line in (directory/'cost-ledger.jsonl').read_text().splitlines():
   x=json.loads(line);calls[x['id']]=x
 if (directory/'wire-audit.jsonl').exists():wire=[json.loads(x) for x in (directory/'wire-audit.jsonl').read_text().splitlines()]
 settled=[x for x in calls.values() if x['status']=='settled']
 return {'requests':len(calls),'settled':len(settled),'reserved':sum(x['status']=='reserved' for x in calls.values()),'prompt_tokens':sum(x.get('usage',{}).get('prompt_tokens',0) for x in settled),'completion_tokens':sum(x.get('usage',{}).get('completion_tokens',0) for x in settled),'cached_tokens':sum(x.get('usage',{}).get('cached_tokens',x.get('usage',{}).get('prompt_tokens_details',{}).get('cached_tokens',0)) for x in settled),'settled_cost_cny':sum(x['charge_cny'] for x in settled),'wire_text_bytes':sum(x['text_bytes'] for x in wire),'image_blocks':sum(len(x['images']) for x in wire),'roles':dict(collections.Counter(x['role'] for x in wire))}
out={'at':time.time(),'root':str(R),'plan':read(R/'plan.json'),'solve':[],'learning':[],'initial_input_proof':read(R/'LEARNING-INPUT-VERIFY.json')}
for n in ['progress.json','completion.json','learning-probe-completion.json']:
 if (R/n).exists():out[n]=read(R/n)
for row in out['plan']['tasks']:
 pair={}
 for variant in ['current','zhv2']:
  d=R/'cases'/row['id']/variant;v={'variant':variant,'task_id':row['id'],'usage':usage(d),'frames':len(list(d.glob('frame-*.png')))}
  if (d/'result.json').exists():v['result']=read(d/'result.json')
  if (d/'status.json').exists():v['status']=read(d/'status.json')
  pair[variant]=v
 out['solve'].append({'task_id':row['id'],'variants':pair,'paired_valid':all(v.get('result',{}).get('status')=='completed' and v['result'].get('official_score') is not None for v in pair.values())})
for lane in ['learn_task','learn_workflow']:
 pair={}
 for variant in ['current','zhv2']:
  d=R/'learning'/variant/lane;v={'variant':variant,'usage':usage(d)}
  if (d/'proposal.json').exists():v['proposal']=read(d/'proposal.json')
  pair[variant]=v
 out['learning'].append({'lane':lane,'variants':pair,'paired_valid':all(v['usage']['requests']==v['usage']['settled']==1 and v['usage']['reserved']==0 and 'proposal' in v for v in pair.values())})
paired=[x for x in out['solve'] if x['paired_valid']]
out['paired_solve_count']=len(paired);out['solve_totals']={}
for variant in ['current','zhv2']:
 rows=[x['variants'][variant] for x in paired];out['solve_totals'][variant]={'successes':sum(x['result']['official_score']==1 for x in rows),'tasks':len(rows),'prompt_tokens':sum(x['usage']['prompt_tokens'] for x in rows),'completion_tokens':sum(x['usage']['completion_tokens'] for x in rows),'model_calls':sum(x['usage']['requests'] for x in rows),'image_blocks':sum(x['usage']['image_blocks'] for x in rows),'settled_cost_cny':sum(x['usage']['settled_cost_cny'] for x in rows),'GUI_calls':sum(x['result'].get('gui_actions',0) for x in rows)}
plan=out['plan'];out['original_registry_unchanged']=hashlib.sha256(Path(plan['original_registry']).read_bytes()).hexdigest()==plan['original_registry_sha256']
p=R/'SUMMARY.json';tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(out,ensure_ascii=False,indent=2));tmp.replace(p)
print(json.dumps(out,ensure_ascii=False))
