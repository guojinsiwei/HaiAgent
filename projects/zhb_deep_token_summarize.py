from pathlib import Path
import json,collections,statistics
ls=Path('projects/zhb-deep-token-audit-20261112.txt').read_text(encoding='utf-8-sig').splitlines();rows=[json.loads(s[5:]) for s in ls if s.startswith('CALL ')];total=sum((x['input'] or 0)+(x['output'] or 0) for x in rows)
print('COVERAGE',len(rows),sum(x['matched'] for x in rows),'total',total)
def stats(a):
 return {'calls':len(a),'tokens':sum((x['input'] or 0)+(x['output'] or 0) for x in a),'input':sum(x['input'] or 0 for x in a),'text_mean':statistics.mean(x['text_chars'] for x in a) if a else None,'images_mean':statistics.mean(x['images'] for x in a) if a else None,'images_max':max((x['images'] for x in a),default=0),'dupe_image_slots':sum(x['images']-x['unique_images'] for x in a),'repair_calls':sum(x['repair'] for x in a),'dupchars':sum(x.get('duplicate_long_string_chars',0) for x in a),'textchars':sum(x['text_chars'] for x in a)}
for role in ['solver','monitor','planner','converter','critic']:
 a=[x for x in rows if x['role']==role];print('ROLE',role,stats(a));f=collections.Counter();
 for x in a:f.update(x['fields'])
 print('FIELDS',role,f.most_common(16));print('REPAIRS',role,stats([x for x in a if x['repair']]));print('OUTPUTS',role,collections.Counter((x['stage'],x['verdict'],x['decision']) for x in a))
print('REPAIR_TOTAL',stats([x for x in rows if x['repair']]))
print('IMAGE_HEAVY',stats([x for x in rows if x['images']>=8]))
print('SOFT_OVERFLOW',stats([x for x in rows if (x.get('management') or {}).get('soft_overflow')]))
print('REJECTIONS',next(s for s in ls if s.startswith('REJECTIONS ')))
for role in ['monitor','planner','solver']:
 a=[x for x in rows if x['role']==role]
 print('TOP',role,[(x['task'],x['frame'],x['input'],x['text_chars'],x['images'],x['repair']) for x in sorted(a,key=lambda x:x['input'] or 0,reverse=True)[:5]])
 # Exact repeated complete payload fields within the same task across successive role calls.
 prev={};saved=collections.Counter();same_images=0
 for x in a:
  p=prev.get(x['task']);prev[x['task']]=x
  if not p:continue
  if x['image_hashes']==p['image_hashes']:same_images+=1
  for k,h in x['field_hashes'].items():
   if p['field_hashes'].get(k)==h:saved[k]+=x['fields'][k]
 print('REPEAT_FIELDS',role,saved.most_common(12),'sameimages',same_images)
print('ALL_DUPIMAGES',stats([x for x in rows if x['images']>x['unique_images']]))
print('SAMPLE_OVERFLOW')
for x in [x for x in rows if (x.get('management') or {}).get('soft_overflow')][:3]:print({k:x.get(k) for k in ['task','frame','role','text_chars','management','fields','images']})
