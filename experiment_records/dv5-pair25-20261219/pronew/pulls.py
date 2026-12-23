import subprocess, json, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
base=Path(__file__).resolve().parent
tasks=list(json.loads((base/'pro-files.json').read_bytes()))
def get(t):
 tag='ghcr.io/scaleapi/swe-bench_pro-v2:'+t
 f=(base/('pull-'+t.split('-')[1][:7]+'.log'))
 if subprocess.run(['docker','image','inspect',tag],capture_output=True).returncode==0:return
 with f.open('ab') as stream:
  for attempt in range(3):
   r=subprocess.run(['docker','pull',tag],stdout=stream,stderr=stream,timeout=1200)
   print(t[:47],r.returncode,flush=True)
   if not r.returncode:return
   time.sleep(8)
with ThreadPoolExecutor(4) as x:list(x.map(get,tasks))
