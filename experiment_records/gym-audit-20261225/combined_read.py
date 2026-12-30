"""Read final attempt usage & outcome only. Run via stdin from gym-fork20-20261225."""
import json,sys,csv
from pathlib import Path as P
def rd(f):return json.loads(f.read_bytes())if f.exists()else {}
dirs=['dsh-v4-rs200-official-20261223-r2','swe-verified-r2-clean60-20261224','swe-verified-r2-clean60-t14-20261224','swe-verified-r2-high13-20261224','swe-verified-r2-extra5-20261224','gym-fork20-20261225']
out=csv.writer(sys.stdout,lineterminator='\n')
out.writerow('bench task repeat arm score tokens requests unknown model_versions attempt source'.split())
for i,name in enumerate(dirs):
 d=P('..')/name
 p=rd(d/'design.json');tasks={x['id']:x['task'] for x in p['points']}
 for k,n,a in p['jobs']:
  task=tasks[k]
  if i==0 and (a=='high' or task.endswith(('-4687','-6599'))):continue
  if i in [1,2] and a=='high' or i==3 and a!='high':continue
  last=sorted((d/'runs'/k/str(n)/a).glob('attempt-*'))
  if not last:continue
  r=last[-1];g=rd(r/'official.json')
  if not g:continue
  assert [g['point'],g['repeat'],g['arm'],g['plan']]==[k,n,a,p['id']]
  if i==4 and task.endswith('-4661'):
   fix=rd(d/'maintenance-2257/regrade-4661'/'-'.join(r.parts[-3:])/'corrected.json')
   assert fix['accepted'] and fix['original_grade_id']==g['grade_id']and g['patch_sha256']==fix['grade']['patch_sha256']
   g.update(fix['grade'])
  rows=[json.loads(l)for l in (r/'physical.jsonl').open('rb')if l.endswith(b'\n')]
  ph=[x for x in rows if x.get('posted')]
  assert all(x['temperature']==((1.3 if a=='high'else 1.2)if x['role']=='solver'else .3)for x in ph)
  versions=sorted(set('|'.join(str(x.get(key,''))for key in ('endpoint','requested','returned','version','snapshot','fingerprint'))for x in ph))
  out.writerow(['SWE-Gym' if i==5 else 'SWE-Verified',task,n,a,int(g['score']),sum(x.get('tokens')or 0 for x in ph),len(ph),sum(bool(x.get('unknown'))or x.get('tokens')is None for x in ph),';'.join(versions),int(r.name.split('-')[-1]),str(r.relative_to('..'))])
