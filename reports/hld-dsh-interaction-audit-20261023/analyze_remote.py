from pathlib import Path
import json, collections, datetime
B=Path('/mnt/sdb/home/lizh639');R=B/'appworld-three-arm30-20261018'
hist=json.loads((B/'hld-recuris-expansion-20261020/historical-appworld30.json').read_text())
selected=[dict(arm=x['arm'],task=x['task'],job=x['job'],path=str(Path(x['source_file']).parent)) for x in hist['selected'] if x['arm']=='hld']
pool=collections.defaultdict(list)
for f in (R/'jobs').glob('dsh--*/health.json'):
 d=json.loads(f.read_text())
 if d.get('grading')=='complete':pool[d['task']].append((d,f))
for t,rs in pool.items():
 d,f=max([x for x in rs if x[0].get('official_success')] or rs,key=lambda x:x[0].get('ended',0))
 selected.append(dict(arm='dsh',task=t,job=d['job'],path=str(f.parent)))
out=[]
for row in selected:
 p=Path(row['path'])/'audit';events=collections.Counter();errors=collections.Counter();verdicts=collections.Counter();seen=set();first_review=None;first_submit=None;outcomes=0
 for f in (p/'kz').glob('*.jsonl'):
  for l in f.open():
   try:e=json.loads(l)
   except ValueError:continue
   key=(e.get('session'),e.get('commitSeq'),e.get('eventIndex'))
   if 'commitSeq' in e:
    if key in seen:continue
    seen.add(key)
   ev=e.get('event','?');events[ev]+=1
   if ev=='semantic_plan_failed':errors[str(e.get('error'))]+=1
   if ev=='completion_review':verdicts[(e.get('critic') or {}).get('decision','?')]+=1
   if ev=='completion_intent' and first_review is None:first_review=e.get('time')
   if ev=='outcome':
    text=(e.get('evidence') or {}).get('stdout') or ''
    for line in text.splitlines():
     if line.startswith('APPWORLD_AUDIT '):
      try:a=json.loads(line[len('APPWORLD_AUDIT '):])
      except ValueError:continue
      if a.get('submitted') is True and first_submit is None:first_submit=e.get('time')
 roles=collections.defaultdict(collections.Counter);stack=[];after=collections.Counter();after_submit=collections.Counter()
 for l in (p/'shared.jsonl').open():
  try:e=json.loads(l)
  except ValueError:continue
  if e.get('event')=='request':
   role=e.get('role','?');stack.append(role);roles[role]['requests']+=1
   if first_review and e['time']>first_review:after[role]+=1
   if first_submit and e['time']>first_submit:after_submit[role]+=1
  elif e.get('event')=='request_end' and stack:
   role=stack.pop();roles[role]['completed']+=int(e.get('completed') is True)
   u=e.get('usage') or {}
   if u:roles[role]['with_usage']+=1
   for k in ['inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens']:roles[role][k]+=u.get(k,0) or 0
 out.append(dict(**row,roles={k:dict(v) for k,v in roles.items()},events=dict(events),planner_errors=dict(errors),critic_decisions=dict(verdicts),first_review=first_review,requests_after_review=dict(after),first_submitted_observed=first_submit,requests_after_submitted=dict(after_submit)))
print(json.dumps(dict(checked_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),records=out),ensure_ascii=False,indent=2))
