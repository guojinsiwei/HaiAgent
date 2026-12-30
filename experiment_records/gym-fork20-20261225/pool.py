from pathlib import Path as P
import collections,json,datetime,time
C=collections.Counter
def rd(f):return json.loads(P(f).read_bytes()) if P(f).is_file() else {}
def rows(f):return [json.loads(x) for x in f.read_bytes().splitlines(keepends=True) if x.endswith(b'\n')] if f.is_file() else []
import sys,os,hashlib,re,subprocess
from pathlib import Path
import pyarrow.parquet as pq
B=P(__file__).resolve().parent
base=B.parent.parent
R=base/'delta-r9-20261216'
T=base/'delta-r52-train-20261215-r3p-fix'
from delta2_evo.datasets import host as h
sha=lambda b:hashlib.sha256(b).hexdigest()
def encoded(d):return json.dumps(d,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()
def save(p,x):p.write_bytes(encoded(x)+b'\n')
import subprocess
ims=set(subprocess.check_output(['docker','image','ls','--no-trunc','--format','{{.ID}}'],text=True).splitlines())
def walk():
 for root in sorted(base.glob('delta-r*')):
  if not (root/'runs').is_dir():continue
  for f in sorted(root.glob('runs/*/*/*/audit/official.json' if 'r52-train' in root.name else 'runs/*/*/audit/official.json')):
   g=rd(f);t=g.get('id','')
   if not t.startswith('swegym:'):continue
   job=f.parents[1];d=job.parent;z=rd(d/'outcome.json');res=rd(job/'result.json')
   if not (job/'scratch/model.patch').is_file() or not res:continue
   yield root,job,z,res,g,t.split(':')[1]
import re
def events(d):
 files=list((d/'audit/kz').glob('*.jsonl'))
 if len(files)!=1:return
 ev={x['evidence']['callId']:x['evidence'] for x in rows(files[0]) if x.get('evidence') and x['event']=='outcome'}
 pending={};n=0
 for x in rows(d/'audit/dsh.jsonl'):
  if x['type']=='tool_call':pending[x['callId']]=x;continue
  if x['type']!='tool_result':continue
  n+=1
  c=pending.pop(x['callId'])
  if c['tool'].startswith('kz_'):continue
  if x['status']=='error' and '"executed":false' in str(x['result']):continue
  if not x['callId'] in ev:return
  e=ev[x['callId']]
  if not e.get('executed'):return
  yield n,c,x,e

def run():
 os.umask(0o077)
 assert B.name=='gym-fork20-20261225' and not (B/'design.json').exists()
 parq=R/'assets/swegym.parquet'
 assert sha(parq.read_bytes())==h.SWE_SHA
 ps={it['instance_id']:it['problem_statement'] for it in pq.read_table(parq,columns=['instance_id','problem_statement']).to_pylist()}
 im={q['task']:q['image_id'] for q in rd(R/'gym_ready.json')}
 empty=B/'zero.diff'
 if not empty.exists():empty.touch()
 assert empty.read_bytes()==b''
 best={}; wins=set(); fail=set(); reasons=C(); stats=C()
 for r,d,z,res,g,t in walk():
  if t not in im or im[t] not in ims:continue
  if g.get('score')==1:wins.add(t);continue
  if g.get('score')!=0 or res.get('score')!=0 or z.get('status') not in ('scored','matched'):continue
  sub=d/'scratch'
  if not (sub/'model.patch').stat().st_size or not (sub/'report.json').exists():continue
  rr=rd(sub/'report.json').get(t.lower(),{})
  if rr.get('resolved') is not False or not rr.get('patch_successfully_applied') or not rr.get('tests_status',{}).get('FAIL_TO_PASS',{}).get('failure'):continue
  if (not (sub/'work/EVO_TASK.md').is_file() or (sub/'work/EVO_TASK.md').is_symlink() or
      (sub/'work/EVO_TASK.md').read_bytes()!=ps[t].encode() or not (sub/'ref/index').is_dir() or
      res['environment']!=h.digest([t,im[t],h.SWE_SHA,h.FORK])):continue
  fail.add(t)
  keys=set(); rec=[];hits=[];scope=None; choices=[]
  for n,c,x,e in events(d):
   tool=c['tool']
   if tool not in ('read','glob','grep') or e['before']!=e['after'] or (scope and scope!=e['before']):break
   if e['tool']!=tool or not isinstance(x['result'],str):break
   scope=e['before']
   cmd=c['input']
   path=cmd.get('file_path',cmd.get('path','.'))
   if (str(path).startswith('/') and not str(path).startswith('/testbed/')) or '..' in P(path).parts:break
   rec.append(dict(tool=tool,input=cmd,result=x['result'],status=x['status']))
   if len(encoded(rec))>85000:break
   kind='miss' if e.get('noMatch') or re.search(r'(?i)No (?:matches|files) (?:found|matched)',x['result'][:350]) else 'read_error' if e.get('failureObserved') or e.get('nativeToolError') or e.get('exitCode') or x['status']=='error' else 'exact_repeat' if encoded(rec[-1]) in keys else 'repeat_query' if encoded(cmd) in keys else ''
   keys.update([encoded(cmd),encoded(rec[-1])])
   if not kind:continue
   hits.append((n,kind))
   if len(rec)<4:continue
   if re.search(rb'(?i)sk-[\w-]{16,}|BEGIN .{0,20}PRIVATE KEY|Bearer [a-z0-9_.-]{20,}|/opt/miniconda3/pkgs/|/opt/evo-base|/opt/experiment/',encoded([rec,ps[t]])):break
   if len(hits)<2 and kind=='repeat_query':continue
   rank=(min(len(hits),3),int(kind!='repeat_query'),-abs(len(rec)-9),-len(encoded(rec)))
   choices.append((rank,n,list(rec),list(hits)))
  if not choices:continue
  rank,cut,recs,hs=max(choices,key=lambda v:v[0])
  if t in best and rank<=best[t][0]:continue
  blob=(d/'audit/dsh.jsonl').read_bytes()
  count=0;raw=bytearray()
  for ln in blob.splitlines(keepends=True):
   raw.extend(ln)
   if json.loads(ln)['type']=='tool_result':count+=1
   if count==cut:break
  if not any(q['type']=='tool_result' for q in rows(d/'audit/dsh.jsonl')[len(raw.splitlines()):]):continue
  tree=subprocess.check_output(['git','--git-dir='+str(sub/'ref/index'),'rev-parse','HEAD^{tree}'],text=True).strip()
  jid=sha(encoded([t,sha(raw),tree]))
  proof={str(p.relative_to(d)):sha(p.read_bytes()) for p in [d/'audit/dsh.jsonl',d/'audit/official.json',d/'result.json',sub/'report.json',sub/'model.patch',sub/'work/EVO_TASK.md',next((d/'audit/kz').glob('*.jsonl'))]}
  src=dict(run=str(d),score=0,sha_trace=sha(blob),prefix_sha256=sha(raw),files=proof,environment=res['environment'],original=d.name,
     scope=scope,blockers=hs,versions=res['versions'],cut=cut,original_status=z['status'])
  point=dict(task=t,id=jid,benchmark='swegym',instruction=ps[t],records=recs,cut=cut,image=im[t],source=src,
    source_sha=res['environment'],snapshot=str(empty),restore_sha=sha(b''),initial_sha=tree,worktree_sha=tree)
  best[t]=(rank,point)
 out=B/'pool'
 out.mkdir(exist_ok=True)
 for t,(rank,p) in sorted(best.items()):
  p['source']['other_pass']=t in wins
  save(out/(t+'.json'),p)
  print(t,int(t in wins),len(p['records']),','.join(k[1] for k in p['source']['blockers'][-3:]),flush=True)
 print('n',len(best),'overlap',len(wins&set(best)),'all',len(fail),flush=True)
if __name__=='__main__':run()
