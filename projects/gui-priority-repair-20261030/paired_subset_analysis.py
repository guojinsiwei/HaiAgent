"""Compare the same task IDs; separate completed-subset selection effects."""
from pathlib import Path
import json,time
P=Path('/data/share/lizh639');D=P/'gui-priority-repair-20261030';C=Path(json.loads((D/'focus-stop-pointer.json').read_text())['root'])
read=lambda p:json.loads(p.read_text())
rows=read(D/'comparison.json')['rows'];by={}
for r in rows:
 if r['benchmark']=='webarena_verified':by.setdefault(r['method'],{})[r['task']]=r
inventory=read(C/'web-cohort-inventory.json')['rows'];S={r['task'] for r in inventory if r['complete']};remaining={r['task'] for r in inventory if not r['complete']}
pair=[]
for task in sorted(S):
 a=by['YZ'][task];b=by['bare'][task]
 if a['normal'] and b['normal']:pair.append(dict(task=task,yz_correct=a['score']==1,bare_correct=b['score']==1))
subsets={}
for method in ['YZ','vlaa_gui','asm','agent_s1_fixed']:
 subsets[method]={}
 for label,ids in [('bare_already_completed',S),('bare_remaining',remaining)]:
  available=[by[method][t] for t in ids if by[method][t]['normal']]
  subsets[method][label]=dict(correct=sum(r['score']==1 for r in available),normal_completed=len(available),subset_total=len(ids))
value=dict(time=time.time(),snapshot_only=True,completed_subset_size=len(S),remaining_subset_size=len(remaining),paired_tasks=len(pair),yz_correct=sum(x['yz_correct'] for x in pair),bare_correct=sum(x['bare_correct'] for x in pair),both_correct=sum(x['yz_correct'] and x['bare_correct'] for x in pair),only_yz=sum(x['yz_correct'] and not x['bare_correct'] for x in pair),only_bare=sum(not x['yz_correct'] and x['bare_correct'] for x in pair),neither=sum(not x['yz_correct'] and not x['bare_correct'] for x in pair),other_methods_by_subset=subsets,pairs=pair)
(C/'paired-before-focus.json').write_text(json.dumps(value,ensure_ascii=False,indent=2));print(json.dumps({k:v for k,v in value.items() if k!='pairs'},ensure_ascii=False),flush=True)
