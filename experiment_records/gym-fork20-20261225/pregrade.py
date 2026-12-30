import os,concurrent.futures as futures,traceback,sys
from infra_tb import read,save,sha,serial,now,redact
from pathlib import Path as P
import mixed_gym as g
B=P(__file__).resolve().parent
def check(pt):
 t=pt['task']
 meta=pt['source']
 f=P(meta['run'])
 assert meta['score']==0 and all(sha((f/n).read_bytes())==digest for n,digest in meta['files'].items())
 assert read(f/'audit/official.json')==dict(id='swegym:'+t,score=0)
 r=read(f/'scratch/grader.json')
 assert r['verified'] and not r.get('issues') and not r.get('diagnostic')
 assert pt['restore_sha']==sha(b'') and pt['worktree_sha']==pt['initial_sha']
 assert all(x['tool'] in ('read','grep','glob') for x in pt['records'])
 assert pt['cut']==meta['blockers'][-1][0]
def process(f):
 p=read(f);t=p['task'];d=B/'priors'/t
 try:
  check(p)
  if (d/'audit/official.json').exists():return
  if d.exists():raise ValueError('already tried')
  result=g.grade_point(p,d)
  v=read(d/'audit/official.json')
  assert result==0 and v['tests']['FAIL_TO_PASS'][1] and v['point']==p['id']
  print(now(),t,'ok',v['tests']['FAIL_TO_PASS'],flush=True)
 except Exception as e:
  print(now(),t,'issue',redact(repr(e))[:150],flush=True)
  save(B/'prep-errors'/(t+'.json'),dict(at=now(),error=redact(repr(e)),lines=[(P(row.filename).name,row.lineno) for row in traceback.extract_tb(e.__traceback__)]))
if __name__=='__main__':
 os.umask(0o077)
 import fcntl
 holder=(B/'pregrade.lock').open('a')
 fcntl.flock(holder,fcntl.LOCK_EX|fcntl.LOCK_NB)
 assert not (B/'design.json').exists()
 g.adapter()
 pts=sorted((B/'pool').glob('*.json'),key=lambda f:(not read(f)['source']['other_pass'],f.name))
 with futures.ThreadPoolExecutor(4) as ex:
  list(ex.map(process,pts[:2] if '--pilot' in sys.argv else pts))
 print('done',flush=True)
