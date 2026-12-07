"""Reclaim only old, stopped, explicitly owned trial site containers.

Never stop a container, force removal, remove volumes/images, or delete host data.
"""
from pathlib import Path
import datetime,gzip,hashlib,http.client,json,os,re,shutil,socket,time,urllib.parse
ROOT=Path('/data/share/lizh639');OUT=ROOT/'owned-disk-cleanup-20261030'
OUT.mkdir(exist_ok=True);(OUT/'container-logs').mkdir(exist_ok=True)
class UnixConnection(http.client.HTTPConnection):
 def connect(self):
  self.sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);self.sock.settimeout(self.timeout);self.sock.connect('/var/run/docker.sock')
def request(method,path,query=None):
 c=UnixConnection('localhost',timeout=30);url=path+('?' + urllib.parse.urlencode(query) if query else '')
 c.request(method,url);r=c.getresponse();return c,r
def api(path,query=None):
 c,r=request('GET',path,query)
 try:
  data=r.read();assert r.status==200,(r.status,data[:200]);return json.loads(data)
 finally:c.close()
def save(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2))
pattern=re.compile(r'^(suz-mb-[0-9a-f]{12}|suz-sem50-web-[0-9a-f]{10}|opencua516-web-[0-9a-f]{10}|opencua-match100-web-[0-9a-f]{10})-(site|shopping|shopping-admin|reddit|gitlab|map)$')
def eligible(x):
 labels=x.get('Config',{}).get('Labels') or {};state=x.get('State',{});name=x.get('Name','').lstrip('/')
 if labels.get('owner')!='lizh639' or not pattern.fullmatch(name) or state.get('Status')!='exited' or state.get('Running'):return False
 end=datetime.datetime.fromisoformat(state['FinishedAt'].replace('Z','+00:00'))
 return (datetime.datetime.now(datetime.timezone.utc)-end).total_seconds()>=86400
before=shutil.disk_usage(ROOT);save(OUT/'before-space.json',dict(time=time.time(),path=str(ROOT),total=before.total,used=before.used,free=before.free))
rows=api('/containers/json',dict(all=1,filters=json.dumps({'label':['owner=lizh639'],'status':['exited']})))
selected=[x for x in rows if pattern.fullmatch(x['Names'][0].lstrip('/')) and x['Created']<time.time()-86400]
selected.sort(key=lambda x:x['Created'])
save(OUT/'candidate-sites.json',[dict(id=x['Id'],names=x['Names'],created=x['Created'],state=x['State'],labels=x.get('Labels')) for x in selected])
running_before=api('/containers/json',dict(filters=json.dumps({'label':['owner=lizh639']})))
save(OUT/'running-before.json',[dict(id=x['Id'],names=x['Names'],state=x['State']) for x in running_before])
print(json.dumps(dict(candidates=len(selected),running_owned=len(running_before),free_before_gib=round(before.free/1024**3,2))),flush=True)
removed=[];skipped=[]
for row in selected[:120]:
 ident=row['Id'];target=OUT/'container-logs'/ident
 try:
  x=api('/containers/'+ident+'/json')
  if not eligible(x):skipped.append(dict(id=ident,reason='Eligibility recheck failed'));continue
  # Preserve metadata without any environment variable values or secret files.
  metadata=dict(Id=ident,Name=x['Name'],State=x['State'],Image=x['Image'],Labels=x['Config'].get('Labels'),Mounts=x.get('Mounts'))
  save(target.with_suffix('.json'),metadata)
  c,response=request('GET','/containers/'+ident+'/logs',dict(stdout=1,stderr=1,timestamps=1))
  digest=hashlib.sha256();count=0
  try:
   if response.status!=200:raise RuntimeError('Log archival HTTP '+str(response.status))
   with gzip.open(target.with_suffix('.dockerlog.gz'),'wb') as stream:
    while True:
     chunk=response.read(65536)
     if not chunk:break
     count+=len(chunk)
     if count>64*1024*1024:raise RuntimeError('Log exceeds safe archive bound; container retained')
     digest.update(chunk);stream.write(chunk)
  finally:c.close()
  x=api('/containers/'+ident+'/json')
  if not eligible(x):raise RuntimeError('Container changed state; retained')
  # Explicit false arguments: all bind mounts, named/anonymous volumes, images
  # and every running container remain outside this deletion operation.
  c,response=request('DELETE','/containers/'+ident,dict(force='false',v='false'))
  try:
   data=response.read()
   if response.status!=204:raise RuntimeError('Removal HTTP '+str(response.status)+': '+data[:150].decode(errors='replace'))
  finally:c.close()
  removed.append(dict(id=ident,name=x['Name'],log_bytes=count,log_sha256=digest.hexdigest(),removed_at=time.time()))
 except Exception as exc:skipped.append(dict(id=ident,error=type(exc).__name__+': '+str(exc)[:250]))
 current=shutil.disk_usage(ROOT)
 save(OUT/'cleanup-progress.json',dict(time=time.time(),removed=removed,skipped=skipped,free_before=before.free,free_now=current.free,net_free_increase=current.free-before.free))
 if len(removed)%10==0 and removed:print(json.dumps(dict(removed=len(removed),skipped=len(skipped),net_free_increase_gib=round((current.free-before.free)/1024**3,2))),flush=True)
 if current.free-before.free>=100*1024**3:break
 if len(skipped)>=8:break
after=shutil.disk_usage(ROOT)
receipt=dict(time=time.time(),removed=removed,skipped=skipped,free_before=before.free,free_after=after.free,net_free_increase=after.free-before.free,
 owner_filter='lizh639',only_stopped_trial_sites=True,minimum_finished_age_hours=24,force=False,remove_volumes=False,images_removed=False,host_files_deleted=False)
save(OUT/'cleanup-receipt.json',receipt)
print(json.dumps(dict(done=True,removed=len(removed),skipped=len(skipped),free_after_gib=round(after.free/1024**3,2),net_free_increase_gib=round((after.free-before.free)/1024**3,2))),flush=True)
