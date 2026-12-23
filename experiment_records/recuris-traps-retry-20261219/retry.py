"""Single fresh Recuris trial, old broken trial read-only."""
import os,sys,tempfile,subprocess,time,fcntl,json
os.environ['PAIR_SOURCE']='7f6523d7b879ebedf5f1748e7b7a5fd9d7585cde21a82e1e0b32976fb65940a1'
from prepare import H,B,L,N,R,read,digest,sha,cfg,dump,free,P
from retry_protocol import patched
assert __name__=='__main__' and __debug__ and sys.argv[1:] in (['check'],['start'])
os.umask(0o077)
paid=sys.argv[1]=='start'
lock=(H/'run.lock').open('a')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
assert free() and not (H/'live').exists() and not (L/'launched').exists() and not list((L/'runs').iterdir())
O=B/'dv5-pair25-20261219'
V=(O/'live').resolve(strict=True)
prior=read(V/'checked.json')
assert digest(prior)==read(V/'launched')['signature']=='628929d316e79b53fa3b14965c69b1ab8ef7d3d5648a45056f97363879e722c6'
assert all(sha(path)==v for path,v in prior['files'].items())
assert prior['configuration']==dict(cfg,name=O.name) and read(L/'campaign.json')==cfg
original,=[c for c in prior['jobs'] if c['label']=='recuris' and c['row']['id']=='longcli:61810_traps']
old=V/'runs'/original['job']
assert original['job']=='1d770e0436f9589ef025' and original['behavior']==R
old_result=read(old/'outcome.json')
a=old/'parent/audit'
assert old_result['status']=='error' and old_result['reason']=='invalid_gpt_tool_arguments' and not old_result['official_present'] and not (a/'official.json').exists()
assert all(read(V/'runs'/c['job']/'outcome.json')['status']=='scored' for c in prior['jobs'] if c['label']=='recuris' and c!=original)
ev=[json.loads(x) for x in (a/'provider-events.jsonl').read_bytes().splitlines()]
req=[x for x in ev if x['event']=='request']
settled={x['lease'] for x in ev if x['event']=='settlement_accepted'}
assert len(req)==10 and settled=={x['lease'] for x in req}
assert req[-1]['retryOf']==req[-2]['lease'] and req[-1]['request_hash']==req[-2]['request_hash']
for q in req[-2:]:
 assert q['logical_request']==9 and q['role']=='solver'
 rec=[e for e in ev if e['lease']==q['lease']]
 assert not any(e['event']=='release' for e in rec)
 failure,=[e for e in rec if e['event']=='response']
 assert failure['status']==200 and failure['tool_issue']['issues']==['delta_done_mismatch'] and failure['usage_state']=='known'
print('Old fault confirmed. 10 settled, two bad streams, no release, no official grade.',flush=True)

reader=L/'delta2_evo/infra/r3-receipts.mjs'
oldreader=V/'delta2_evo/infra/r3-receipts.mjs'
assert reader.resolve()==reader and reader.stat().st_nlink==1
expected=patched(oldreader.read_text(),False)
if not paid and reader.read_bytes()==oldreader.read_bytes():
 reader.write_text(expected)
assert reader.read_text()==expected
from environment import engine,gate,ex,host,five,runtime,case,smoke,pin,save
sys.path.append(str(O))
from longnew import adapter
assert P(adapter.__file__)==O/'longnew/adapter.py'
row=original['row']
assert row==adapter._row('61810_traps')
five.rows[row['id']]=row
five.module=lambda benchmark:{'longcli':adapter}[benchmark]
runtime(paid=paid)
old_setup=engine.prepare_files
def setup(job,tmp):
 assert (job['task'],job['source'],job['arm'])==(row['id'],R,'parent')
 assert all(job['prefix_'+k]==0 for k in engine.EMPTY)
 result=old_setup(job,tmp)
 path=tmp/'infra/pair-responses.mjs'
 path.write_text(patched(path.read_text(),True))
 return result
engine.prepare_files=setup
c=case(row,'recuris',original['experiment']+'-fresh-1')
assert c==dict(original,experiment=c['experiment'],job=c['job']) and c['job']!=original['job']
job=engine.make(row,'parent',c['experiment'],c['policy'])
assert not any(job['prefix_'+k] for k in engine.EMPTY)
pins={str(x):sha(x) for x in [H/'retry.py',H/'test-retry.mjs',H/'retry_protocol.py',H/'prepare.py',H/'environment.py',H/'source.json',H/'recuris-check.mjs',H/'recuris-loader.mjs',H/'recuris.json',L/'campaign.json',H/'python/bin/python3']}
for f,h in prior['files'].items():
 p=P(f)
 if p.is_relative_to(V):
  new=L/p.relative_to(V)
  if new.parent==L/'plans':continue
  if new not in (reader,L/'campaign.json'):assert sha(new)==h,new
  pins[str(new)]=sha(new)
 else:pins[str(p)]=h
with tempfile.TemporaryDirectory(dir=L) as d:
 t=P(d)
 setup(job,t)
 guard=t/'infra/pair-responses.mjs'
 guard_hash=sha(guard)
 if not paid:
  subprocess.run([L/'assets/node/bin/node',H/'test-retry.mjs',guard,reader,t],check=True,timeout=45)
plan=dict(configuration=cfg,jobs=[c],original=original,files=pins,guard=guard_hash,groups=['longcli'],excluded=[])
pin()
if not paid:
 test=smoke(row,'recuris','gate-'+str(time.time_ns()))
 dump(L/'checked.json',plan)
 dump(L/'smoke.json',dict(signature=digest(plan),source=R,mode='smoke',offline=[test]))
 print('READY',c['job'],digest(plan),'zero model calls',flush=True)
else:
 assert read(L/'checked.json')==plan and read(L/'smoke.json')['signature']==digest(plan)
 assert free() and all(sha(path)==v for path,v in pins.items())
 assert not list((L/'runs').iterdir())
 (H/'live').symlink_to(L)
 with (L/'launched').open('x') as f:json.dump(dict(pid=os.getpid(),start=time.time(),source=R,signature=digest(plan),n=1),f)
 def progress(done,errors):
  save(L/'progress.json',dict(pid=os.getpid(),time=time.time(),active=[] if done else [c['job']],waiting=[],done=[c['job']] if done else [],errors=errors,held=not free()))
 progress(False,{})
 z=ex.run_one(c)
 errors={}
 if z['status']=='scored':
  a=L/'runs'/c['job']/'parent/audit'
  t=read(a/'pair-transport.json')
  identity=read(a/'pair-identity.json')
  assert identity['source']==R and identity['files']==read(H/'recuris.json') and identity['guard']==guard_hash
  assert t['tokens']>0 and t['ok'] and all(v['requested']==v['returned']==cfg['model'] and v['endpoint']==gate.ENDPOINT for v in t['versions'])
  assert t['requests']<=400 and read(a/'official.json')['score']==z['score']
 else:errors[c['job']]=z.get('reason','failure')
 progress(True,errors)
 save(L/'complete.json',read(L/'progress.json'))
 print('FINISHED',z['status'],errors)
