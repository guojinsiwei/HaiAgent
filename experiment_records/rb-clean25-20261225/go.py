import runner as r, time, traceback, contextlib, runpy,sys
from runner import D,e
r.init()
for i in range(4):
 try:
  assert e.route()['peer']=='offline-peer-10.invalid'
  break
 except OSError:
  if i==3:raise
  time.sleep(3)
done={x[5:] for x in (D/'smoke25.log').read_text().splitlines() if x.startswith('pass ')}
with (D/'smoke25.log').open('a') as out,contextlib.redirect_stdout(out),r.concurrent.futures.ThreadPoolExecutor(5) as pool:
 list(pool.map(r.smoke,[v for k,v in r.rows.items() if k not in done]))
print('offline verified',flush=True)
r.init=lambda:None
runpy.run_path(str(D/'start.py'),run_name='__main__')
