exec((__import__('pathlib').Path(__file__).parent/'analyze.py').read_text().split('S={}')[0])
for name,l in D['lanes'].items():
 print(name,'updates',len(l['updates']))
 statuses=Counter();reasons=Counter()
 for un,ud in l['updates'].items():
  s=ud.get('summary.json',{})
  for ev in s.get('evaluations',[]):statuses[ev.get('status')]+=1;reasons[str(ev.get('reason',ev.get('error')))]+=1
 print('evalstatus',dict(statuses),'reasons',dict(reasons))
 reg=l['registry']['registry.json']
 for cid,c in reg['candidates'].items():
  if c.get('status')=='proposed':print('pending',cid[:15],str(c.get('evaluations',[]))[-500:])
 print('old learning failures',[h for h in reg.get('history',[]) if h.get('event')=='learning_failed'][:2])
