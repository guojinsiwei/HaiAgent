import runner as r
from runner import D,e,save,sha,read,check,policy,concurrent,fcntl,sys,traceback,time
def run(t):
 check()
 exp=e.digest([D.name,t,'rb-clean'])
 folder=D/'formal'/exp[:20]
 if folder.exists():return
 folder.mkdir()
 save(folder/'assignment.json',dict(task=t,experiment=exp,method='rb',source=r.mem[t]['origin']))
 try:
  result=e.engine.solve(r.rows[t],'parent',exp,policy,folder)
  save(folder/'outcome.json',dict(task=t,status='scored',**result))
 except Exception as exc:
  (folder/'error.txt').write_text(traceback.format_exc())
  print('INTERRUPTED',t,type(exc).__name__,flush=True)
if __name__=='__main__':
 h=(D/'run.lock').open('a');fcntl.flock(h,fcntl.LOCK_NB|fcntl.LOCK_EX)
 r.init()
 assert (D/'smoke25.log').read_text().count('pass ')==25
 att=e.route();assert att['peer']=='offline-peer-10.invalid'
 tasks=list(r.rows)
 ordered=[tasks[i+5*j] for i in range(5) for j in (4,3,0,1,2)]
 plan=dict(tasks=ordered,method='rb',workers=8,model='gpt-6.2-sol',effort='low',peer=att['peer'],origin=e.H.name,hashes={p:sha(D/p)for p in ('index.json','loader.mjs','runner.py','common.py','check.mjs','start.py')})
 if (D/'formal-plan.json').exists():assert read(D/'formal-plan.json')==plan
 else:save(D/'formal-plan.json',plan)
 (D/'formal').mkdir(exist_ok=True)
 print('READY',time.time(),len(ordered),flush=True)
 with concurrent.futures.ThreadPoolExecutor(8) as pool:
  first=pool.submit(run,ordered[0])
  a=D/'formal'/e.digest([D.name,ordered[0],'rb-clean'])[:20]/'parent/audit'
  while True:
   if (a/'dsh.jsonl').exists():
    events=list(e.engine.lines(a/'dsh.jsonl'))
    ids={x['callId'] for x in events if x['type']=='tool_call' and x['tool']=='bash'}
    res=[x for x in events if x['type']=='tool_result' and x['callId'] in ids]
    assert not any('invalid output' in str(x.get('result')) for x in res)
    if any(x['status']=='completed' for x in res) and (a/'shell.jsonl').exists():break
   if first.done():
    first.result()
    assert (a.parent/'result.json').exists()
    break
   time.sleep(2)
  print('ACCEPTED',flush=True)
  list(pool.map(run,ordered[1:]))
  first.result()
 print('END',time.time(),flush=True)
