from pathlib import Path as P
import os, fcntl, shutil, sys
import dispatch as d
from pinned import read, save, require, serial, sha, now, B
from preflight import job
from concurrent.futures import ThreadPoolExecutor
import tempfile,threading
T=P(os.environ['T']).resolve()
OLD='7aeffc9afb1f7efe2a0ea1ac0c72e4f32a7b6ba9a47509539a9be20922c6bbc4'
os.umask(0o077)
p=read(B/'design.json');state=read(B/'state.json')
require(B.name=='swe-verified-r2-clean60-20261224' and T==B.parent/'swe-verified-r2-clean60-t14-20261224' and not T.exists(),'scope')
require(state['phase']=='running' and p['id']==OLD==state['plan'] and len(p['jobs'])==60 and p['temperature']=={'delta_v4':1.2,'high':1.6,'rb':1.2},'release')
pid=str(state['pid'])
require(P('/proc',pid,'cwd').resolve()==B and b'clean60.py\x00run' in P('/proc',pid,'cmdline').read_bytes() and not d.gate.held(),'primary')
require(all(sha((B/k).read_bytes())==v for k,v in p['local_files'].items()),'source drift')
T.mkdir()
with (T/'reservation.lock').open('x') as lk:
 fcntl.flock(lk,fcntl.LOCK_EX|fcntl.LOCK_NB)
 for k,v in p['local_files'].items():
  dest=T/k
  dest.parent.mkdir(parents=True,exist_ok=True)
  raw=(B/k).read_bytes()
  if k=='settings200.py':
   assert raw.count(b"'high':1.6")==1
   raw=raw.replace(b"'high':1.6",b"'high':1.4")
  if k=='conditions.mjs':
   assert raw.count(b"arm === 'high' ? 1.6")==1
   raw=raw.replace(b"arm === 'high' ? 1.6",b"arm === 'high' ? 1.4")
  with dest.open('xb') as f:f.write(raw)
 prof=dict(parent=OLD,temperature=dict(p['temperature'],high=1.4),auxiliary_temperature=.3,
           cfg=p['cfg'],experiment=T.name,local_files={k:sha((T/k).read_bytes()) for k in p['local_files']},
           scope='unstarted and verified format failures only, no scored repeats')
 prof['id']=sha(serial(prof))
 save(T/'profile.json',prof)
 # Exercise the historical dispatcher's ownership conflict and draining behavior on a disposable slot first.
 d.plan=p;d.carried={}
 j=next(v for v in p['jobs'] if v[2]=='high')
 with tempfile.TemporaryDirectory(dir=T) as tmp:
  d.B=P(tmp)
  slot=d.dest(j)/'attempt-01'
  save(slot/'job.json',job(prof,j,'formal',1))
  finished=threading.Event()
  try:
   with ThreadPoolExecutor(2) as pool:
    pool.submit(finished.set)
    pool.submit(d.launch,j).result()
  except ValueError as exc:
   require(str(exc)=='slot drift' and finished.is_set() and not (slot/'started.json').exists(),'unsafe handover')
  else:raise RuntimeError('no ownership guard')
  d.B=B
 # Atomically reserve the next unissued high-temperature job for the new profile.
 # The old executor refuses a foreign job before launch and joins its active workers.
 for j in p['jobs']:
  if j[2]!='high' or d.dest(j).exists():continue
  slot=T/'reservation'
  trial=job(prof,j,'formal',1)
  save(slot/'attempt-01/job.json',trial)
  record=dict(at=now(),pid=state['pid'],parent=OLD,profile=prof['id'],reserved=j,trial=trial,
              status='reserved only, no solver, no model call, no score',return_to=str(T/'reservation'))
  save(slot/'ownership.json',record)
  save(T/'transition.json',record)
  dst=d.dest(j)
  dst.parent.mkdir(exist_ok=True,parents=True)
  require(not dst.exists() and not d.gate.held() and P('/proc',pid,'cwd').resolve()==B,'now active')
  slot.rename(dst)
  print('reserved',j,'profile',prof['id'],'previous pool will drain',flush=True)
  break
 else:
  save(T/'transition.json',dict(at=now(),pid=state['pid'],parent=OLD,profile=prof['id'],reserved=None))
  print('no fresh high slots')
