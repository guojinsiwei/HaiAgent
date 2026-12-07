"""Resume the exact official map archive using bounded, validated range downloads."""
import concurrent.futures,fcntl,json,os,sys,time
from pathlib import Path
import requests
R=Path(__file__).resolve().parent;C=R.parent/'opencua-baseline-516-20261026';D=C/'webarena_verified/site-data/map'
url='https://webarena-map-server-data.s3.amazonaws.com/nominatim_volumes.tar';partial=D/'nominatim_volumes.tar.partial';target=D/'nominatim_volumes.tar'
def save(p,v):
 t=p.with_suffix('.range.tmp');t.write_text(json.dumps(v,indent=2));t.replace(p)
lock=(D/'range-repair.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
for p in Path('/proc').glob('[0-9]*/cmdline'):
 try:a=p.read_bytes().split(b'\0')
 except OSError:continue
 if a and a[0].endswith(b'curl') and any(b'nominatim_volumes.tar' in x for x in a):raise RuntimeError('Existing official downloader still active; preserve it')
h=requests.head(url,timeout=(15,30));h.raise_for_status();total=int(h.headers['Content-Length']);etag=h.headers['ETag'];start=partial.stat().st_size if partial.exists() else 0
assert 0<=start<=total and total==124774901760
parts=D/('range-repair-'+str(time.time_ns()));parts.mkdir();save(parts/'manifest.json',dict(url=url,total=total,etag=etag,preserved_prefix_bytes=start))
status=R/'map-range-repair.json';save(status,dict(stage='downloading_missing_ranges',time=time.time(),preserved_prefix_bytes=start,total_bytes=total,parts=str(parts),connections=4,max_rate_mib_each=4,model_calls=0))
record=json.loads((C/'webarena_verified/sites/map.json').read_text());record.update(stage='downloading',repair=str(status));record.pop('error',None);save(C/'webarena_verified/sites/map.json',record)
def download(pair):
 index,lo,hi=pair;file=parts/(str(index)+'.part')
 for attempt in range(5):
  offset=file.stat().st_size if file.exists() else 0
  if offset==hi-lo+1:return file
  try:
   begin=lo+offset;started=time.monotonic();got=0
   with requests.get(url,headers={'Range':f'bytes={begin}-{hi}','If-Match':etag},stream=True,timeout=(15,45)) as r:
    r.raise_for_status();assert r.status_code==206 and r.headers['Content-Range']==f'bytes {begin}-{hi}/{total}'
    with file.open('ab') as out:
     for block in r.iter_content(2**20):
      if block:out.write(block);got+=len(block)
      delay=got/(4*2**20)-(time.monotonic()-started)
      if delay>0:time.sleep(delay)
    assert file.stat().st_size==hi-lo+1
   return file
  except (requests.RequestException,OSError) as e:
   save(parts/(str(index)+'.status.json'),dict(attempt=attempt,error=type(e).__name__,bytes=file.stat().st_size if file.exists() else 0));time.sleep(5)
 raise RuntimeError('Range retry budget exhausted: '+str(index))
try:
 if not target.exists():
  remaining=total-start;chunk=(remaining+3)//4;ranges=[(i,start+i*chunk,min(total-1,start+(i+1)*chunk-1)) for i in range(4) if start+i*chunk<total]
  with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
   futures={pool.submit(download,p):p for p in ranges}
   while not all(f.done() for f in futures):
    save(status,dict(stage='downloading_missing_ranges',time=time.time(),preserved_prefix_bytes=start,total_bytes=total,downloaded_new_bytes=sum(p.stat().st_size for p in parts.glob('*.part')),parts=str(parts),model_calls=0));time.sleep(10)
   for f in futures:f.result()
  assert partial.stat().st_size==start
  save(status,dict(stage='assembling_verified_ranges',time=time.time(),total_bytes=total,model_calls=0))
  with partial.open('ab') as out:
   for i,lo,hi in ranges:
    with (parts/(str(i)+'.part')).open('rb') as src:
     while block:=src.read(8*2**20):out.write(block)
   out.flush();os.fsync(out.fileno())
  assert partial.stat().st_size==total;partial.replace(target)
 save(status,dict(stage='official_volume_extraction',time=time.time(),total_bytes=total,model_calls=0))
 sys.path.insert(0,str(C));from web_assets import provision
 from webarena_verified.environments.container.config import DEFAULT_CONTAINER_CONFIGS
 pair=next((k,v) for k,v in DEFAULT_CONTAINER_CONFIGS.items() if k.value.strip('_').lower()=='map')
 result=provision(pair);save(status,dict(stage=result['stage'],time=time.time(),result=result,model_calls=0))
except Exception as e:
 save(status,dict(stage='needs_attention',time=time.time(),error=type(e).__name__+': '+str(e)[:600],parts=str(parts),model_calls=0));raise
