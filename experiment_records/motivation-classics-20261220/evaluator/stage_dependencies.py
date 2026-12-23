"""Metadata-only projection for the offline grading dependency cache. Run in the staging container."""
import io,json,urllib.request as u
from pathlib import Path
import pyarrow.parquet as pq
REV='78f471bf655a3137b2e8a75af1501690ec009ec3'
URL='https://huggingface.co/datasets/SWE-bench/SWE-bench_Verified/resolve/'+REV+'/data/test-00000-of-00001.parquet'
class Remote(io.RawIOBase):
    def __init__(self):
        self.pos=0
        self.length=6304616
    def readable(self):return True
    def seekable(self):return True
    def tell(self):return self.pos
    def seek(self,p,mode=0):
        self.pos=p+[0,self.pos,self.length][mode]
        return self.pos
    def read(self,n=-1):
        if n<0:raise RuntimeError('unbounded range')
        end=min(self.pos+n,self.length)-1
        if end<self.pos:return b''
        if n>200000:raise RuntimeError('range too large')
        request=u.Request(URL,headers={'Range':f'bytes={self.pos}-{end}'})
        with u.urlopen(request,timeout=45) as r:
            assert r.status==206 and r.headers['Content-Range']==f'bytes {self.pos}-{end}/{self.length}'
            b=r.read(n)
            assert len(b)==end+1-self.pos
            self.pos+=len(b)
            return b
targets=[r['task'] for r in json.loads(Path('/items.json').read_bytes()) if r['repo'] in ('pylint-dev/pylint','pydata/xarray')]
cols=['instance_id','base_commit','environment_setup_commit']
tab=pq.ParquetFile(Remote(),pre_buffer=False).read(columns=cols,use_threads=False)
rows={x['instance_id']:{k:x[k] for k in cols[1:]} for x in tab.to_pylist() if x['instance_id'] in targets}
assert len(rows)==len(targets)
print(len(rows),rows['pylint-dev__pylint-7277'],rows['pydata__xarray-6992'])
if Path('/cache').exists():
    Path('/cache/versions.json').write_text(json.dumps(dict(dataset_revision=REV,targets=rows),indent=2))

import os,re,urllib.error,concurrent.futures
os.umask(0o077)
cache=Path('/cache')
def resource(task):
    item=rows[task]
    repo=task.rsplit('-',1)[0].replace('__','/')
    revision=item['environment_setup_commit'] or item['base_commit']
    assert re.fullmatch('[a-f0-9]{40}',revision)
    path=cache/revision
    path.mkdir(parents=True,exist_ok=True)
    choices=['requirements_test.txt'] if repo=='pylint-dev/pylint' else ['ci/requirements/environment.yml','environment.yml']
    def load(rel):
        assert re.fullmatch(r'(?:ci/requirements/)?environment\.yml|requirements[_a-zA-Z0-9.-]*\.txt',rel)
        p=path/rel
        p.parent.mkdir(exist_ok=True,parents=True)
        if p.exists():return p.read_bytes()
        endpoint='https://raw.githubusercontent.com/'+repo+'/'+revision+'/'+rel
        for attempt in range(3):
            try:
                with u.urlopen(endpoint,timeout=18) as resp:
                    assert resp.status==200 and resp.url==endpoint
                    data=resp.read(1000001)
                    assert 0<len(data)<=1000000
                    p.write_bytes(data)
                    return data
            except urllib.error.HTTPError as exc:
                if exc.code==404:
                    (path/(rel+'.missing')).touch()
                    return None
                if attempt==2:raise
            except OSError:
                if attempt==2:raise
    for rel in choices:
        data=load(rel)
        if data is None:continue
        if repo=='pylint-dev/pylint':
            for line in data.decode().splitlines():
                if line.strip().startswith('-r'):load(line.strip()[2:].strip())
        return
    raise RuntimeError('missing public environment: '+task)
representatives={}
for t,r in rows.items():representatives[r['environment_setup_commit'] or r['base_commit']]=t
with concurrent.futures.ThreadPoolExecutor(4) as pool:list(pool.map(resource,representatives.values()))
import hashlib
manifest={str(p.relative_to(cache)):hashlib.sha256(p.read_bytes()).hexdigest() for p in cache.rglob('*') if p.is_file() and p.name!='lock.json'}
(cache/'lock.json').write_text(json.dumps(manifest,sort_keys=True,indent=2))
print('Public assets ready:',len(rows),'tasks,',len(representatives),'revisions and',len(manifest),'files')

