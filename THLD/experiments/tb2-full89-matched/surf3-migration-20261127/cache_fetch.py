from pathlib import Path
import hashlib,json,os,sys,time,urllib.request
r=Path('/mnt/data3/surf3/thld-tb2-full89-20261127')
p=json.load(sys.stdin);specs=json.loads((r/'ready.json').read_text())['tasks'];start=time.time();done=[]
def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        while data:=f.read(1024*1024):h.update(data)
    return h.hexdigest()
def fetch(index,name,out):
    req=urllib.request.Request('http://172.16.108.236:'+str(p['port'])+'/'+str(index)+'/'+name,headers={'Authorization':'Bearer '+p['token']})
    with urllib.request.urlopen(req,timeout=180) as response,out.open('wb') as f:
        while data:=response.read(1024*1024):f.write(data)
        f.flush();os.fsync(f.fileno())
for i,s in enumerate(specs):
    folder=r/'benchmarks'/Path(s['base']).name/'dependency-cache'/s['task'];folder.mkdir(parents=True,exist_ok=True)
    temp=folder/'ready.json.incoming';fetch(i,'ready.json',temp);meta=json.loads(temp.read_text());os.replace(temp,folder/'ready.json')
    archive=folder/'dependencies.tar'
    if not (archive.exists() and archive.stat().st_size==meta['bytes'] and digest(archive)==meta['archive_sha256']):
        incoming=folder/'dependencies.tar.incoming';fetch(i,'dependencies.tar',incoming)
        assert incoming.stat().st_size==meta['bytes'] and digest(incoming)==meta['archive_sha256'],s['task']
        os.replace(incoming,archive)
    done.append(s['task'])
    (r/'CACHE-TRANSFER.json').write_text(json.dumps(dict(completed=len(done),tasks=done,seconds=time.time()-start)))
    print(json.dumps(dict(completed=len(done),task=s['task'],seconds=round(time.time()-start))),flush=True)
