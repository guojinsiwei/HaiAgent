"""Deploy an isolated eight-case v4 request-layout regression on surf."""
import json
from pathlib import Path
import sys

WORKSPACE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(WORKSPACE/'SAGE_v6/experiments'))
from server_command import run

OUT = WORKSPACE/'SAGE/runs/cache-probe8-20261127'
REMOTE = '/data/share/lizh639/sage-v4-cache-probe8-20261127'
PYTHON = '/data/share/lizh639/sage-3.0.3-zhb186-20261120/.venv/bin/python'

DEPLOY = r"""
import hashlib,json,pathlib,random,shutil,subprocess,sys,time
data=json.load(sys.stdin)
r=pathlib.Path(data['root']);old=pathlib.Path('/data/share/lizh639/sage-v4-v5-learning-step8-20261125')
assert not r.exists(), 'Independent deployment already exists; inspect without overwrite'
read=lambda p:json.loads(p.read_text())
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
cfg=read(old/'deployment.json');base=pathlib.Path(cfg['base'])
pins=read(old/'deployment-pins.json')
for name,expected in pins.items():
 assert sha(pathlib.Path(name))==expected, 'Historical source pin mismatch: '+name
plan=read(old/'matched-plan.json');tasks={row['id']:row for row in plan['tasks']}
effective=read(old/'recovery-20261126-effective-map.json')
graph=read(old/'frozen-policies.json')['policies']['v4']
eligible=[];references={};excluded={}
for tid in plan['test']:
 task=tasks[tid]['task']
 if 'drive.google.com' in json.dumps(task).lower():
  excluded[tid]='Google Drive excluded by user';continue
 rel=f'test/v4/{tid}/attempt-001';p=old/effective.get(rel,rel)
 try:
  result=read(p/'result.json');grade=read(p/'grade.json')
  assert grade['status']=='graded' and isinstance(grade['score'],(int,float))
  assert grade['cleaned'] and grade['wz7_cleanup_verified'] and not grade['cleanup_errors']
  assert result['unknown_usage']==0 and result['repair_unknown_usage']==0
  assert result['graph']==graph and result['settings']==cfg['settings'] and result['repair']==cfg['repair']
  assert grade['run_id']==result['run_id']
 except (OSError,KeyError,AssertionError) as exc:
  excluded[tid]='Incomplete or unmatched reference: '+type(exc).__name__;continue
 eligible.append(tid);references[tid]=(p,result,grade)
selected=random.Random(2302).sample(sorted(eligible),8)
r.mkdir()
for name in ['src/sage3','logs','workers','request-holds','reference']:(r/name).mkdir(parents=True,exist_ok=True)
# Copy the exact production package, then replace only the authorized client.
for p in (base/'SAGE/src/sage3').glob('*.py'):
 shutil.copy2(p,r/'src/sage3'/p.name)
(r/'src/sage3/client.py').write_text(data['client'],encoding='utf-8')
shutil.copy2(old/'shared_gui.py',r/'shared_gui.py')
runner=(old/'regression.py').read_text()
runner=runner.replace('import parallel_test_queue as parallel',
    'import sage3  # Bind the isolated package before shared helpers alter sys.path.\nimport parallel_test_queue as parallel')
runner=runner.replace('task_concurrency=15,api_concurrency=15','task_concurrency=8,api_concurrency=15')
runner=runner.replace('ThreadPoolExecutor(max_workers=15)','ThreadPoolExecutor(max_workers=8)')
start=runner.index('        import sage3, sage5')
end=runner.index('    elif args.one is not None:',start)
runner=runner[:start]+'''        import sage3
        assert str(Path(sage3.__file__).resolve()).startswith(str(ROOT/'src/sage3'))
        assert len(CONFIG['jobs'])==8
        for job in CONFIG['jobs']:
            sage3.Graph.from_dict(job['graph'])
        print('Eight v4 tasks, isolated package, source pins and shared meter verified')
'''+runner[end:]
# Receipt contains only hashes and shape, never credentials or full screenshots.
needle="        return parallel.metered(sdk,actor.role,category,**kwargs)"
replacement='''        job_out = ROOT/CONFIG['jobs'][int(sys.argv[sys.argv.index('--one')+1])]['out']
        content = kwargs['messages'][1]['content']
        receipt = dict(role=actor.role, at=time.time(), model=kwargs['model'], max_tokens=kwargs['max_tokens'],
            layout='stable-context-v1' if content[0].get('text','').startswith('Task context\\n') else 'auxiliary',
            context_sha256=hashlib.sha256(content[0].get('text','').encode()).hexdigest(),
            text_parts=sum(p['type']=='text' for p in content), images=sum(p['type']=='image_url' for p in content))
        with (job_out/'wire-receipts.jsonl').open('a') as stream: stream.write(json.dumps(receipt)+'\\n')
        response = parallel.metered(sdk,actor.role,category,**kwargs)
        with (job_out/'api-usage.jsonl').open('a') as stream:
            stream.write(json.dumps(dict(role=actor.role,at=time.time(),request_id=response.id,
                model=response.model,usage=response.usage.model_dump()))+'\\n')
        return response'''
assert runner.count(needle)==1
runner=runner.replace(needle,replacement)
(r/'regression.py').write_text(runner)
cfg.update(jobs=[],learning=False,task_concurrency=8,api_concurrency=15,seed=2302,
           v4_graph=graph,reference_root=str(old),selection='Random(2302).sample(sorted(eligible frozen v4 test IDs), 8); no score-based selection',
           budget_authorization='User authorized independent eight-case cache probe, prior cumulative budget cancellation retained; per-case caps unchanged',
           method_change='Only sage3/client.py request layout changed; no graph or history changes')
baseline=[]
for tid in selected:
 p,result,grade=references[tid]
 dest=r/'reference'/tid;dest.mkdir()
 for name in ['result.json','grade.json','events.jsonl']:
  shutil.copy2(p/name,dest/name)
 cfg['jobs'].append(dict(arm='v4',category='v4.test.'+tid,task=tasks[tid]['task'],graph=graph,
                         split='test',out='measured/'+tid+'/attempt-001',reference=str(p)))
 baseline.append(dict(task_id=tid,source=str(p),score=grade['score'],status=result['status'],
     project_calls=result['project_calls'],input_tokens=result['input_tokens'],output_tokens=result['output_tokens'],
     assistance_calls=result['assistance_calls'],assistance_tokens=result['assistance_tokens'],
     hashes={name:sha(p/name) for name in ['result.json','grade.json','events.jsonl']}))
def write(name,value):(r/name).write_text(json.dumps(value,ensure_ascii=False,indent=2))
write('deployment.json',cfg)
write('selection.json',dict(seed=2302,eligible=sorted(eligible),excluded=excluded,selected=selected))
write('baseline.json',baseline)
# Preserve raw historical usage using unique role/token/time matching to trace replies.
ledger=[]
for line in (base/'billing.jsonl').open():
 row=json.loads(line)
 if row.get('status')=='settled' and row.get('category','').startswith(old.name+'.v4.'):
  ledger.append(row)
matches=[];unmatched=[];used=set()
for tid in selected:
 events=[json.loads(line) for line in (r/'reference'/tid/'events.jsonl').read_text().splitlines()]
 for reply in events:
  if reply.get('event')!='reply':continue
  candidates=[row for row in ledger if row['role']==reply['role']
    and row['usage']['prompt_tokens']==reply['input_tokens']
    and row['usage']['completion_tokens']==reply['output_tokens']
    and 0<=reply['at']-row['at']<2]
  if len(candidates)==1 and candidates[0]['id'] not in used:
   row=candidates[0];used.add(row['id']);matches.append(dict(task_id=tid,request_number=reply['number'],**row))
  else:unmatched.append(dict(task_id=tid,number=reply['number'],matches=len(candidates)))
write('baseline-usage.json',dict(matching='unique role/input/output and ledger settlement 0..2s before reply',rows=matches,unmatched=unmatched))
newpins=dict(pins)
for p in [*(r/'src/sage3').glob('*.py'),r/'regression.py',r/'shared_gui.py',r/'deployment.json']:
 newpins[str(p)]=sha(p)
write('deployment-pins.json',newpins)
for name,text in data['tests'].items():
 (r/'tests').mkdir(exist_ok=True);(r/'tests'/name).write_text(text,encoding='utf-8')
env=__import__('os').environ.copy();env['PYTHONPATH']=str(r/'src');env['PYTHONDONTWRITEBYTECODE']='1'
checks=[]
for command in [[data['python'],'-B','-m','unittest','discover','-s',str(r/'tests'),'-p','test_request_layout.py','-v'],
                [data['python'],'-B',str(r/'regression.py'),'--check']]:
 proc=subprocess.run(command,capture_output=True,text=True,env=env,cwd=r,timeout=90)
 checks.append(dict(command=command,returncode=proc.returncode,stdout=proc.stdout,stderr=proc.stderr))
write('DEPLOYED.json',dict(at=time.time(),checks=checks,baseline_successes=sum(x['score']==1 for x in baseline),
    baseline_cache_matched=len(matches),baseline_cache_unmatched=unmatched,
    changed_method_files=['client.py'],started=False))
print(json.dumps(dict(root=str(r),selected=selected,baseline=baseline,checks=checks,
    baseline_cache_matched=len(matches),baseline_cache_unmatched=unmatched)))
"""

START = r'''
import fcntl,json,os,pathlib,subprocess,sys,time
data=json.load(sys.stdin);r=pathlib.Path(data['root'])
with (r/'launch.lock').open('a') as lock:
 fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 assert not (r/'LAUNCHED.json').exists(), 'Already launched; never duplicate'
 receipt=json.loads((r/'DEPLOYED.json').read_text())
 assert all(x['returncode']==0 for x in receipt['checks'])
 assert not receipt['baseline_cache_unmatched'], 'Resolve historical billing matches before launch'
 with (r/'coordinator.log').open('x') as log:
  proc=subprocess.Popen([data['python'],'-Bu',str(r/'regression.py')],cwd=r,stdout=log,stderr=subprocess.STDOUT,
                        start_new_session=True,env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1'))
  record=dict(pid=proc.pid,start=(pathlib.Path('/proc')/str(proc.pid)/'stat').read_text().split()[21],at=time.time(),root=str(r))
  (r/'LAUNCHED.json').write_text(json.dumps(record,indent=2))
 print(json.dumps(record))
'''

STATUS = r'''
import json,pathlib,time
r=pathlib.Path('/data/share/lizh639/sage-v4-cache-probe8-20261127')
read=lambda p:json.loads(p.read_text())
rows=[]
for job in read(r/'deployment.json')['jobs']:
 p=r/job['out'];row=dict(task_id=job['task']['id'])
 for name in ['environment-status.json','grade.json','result.json']:
  if (p/name).exists():
   v=read(p/name);row[name]={k:v[k] for k in ('phase','status','score','calls','input_tokens','output_tokens','repair_calls','detail') if k in v}
 for name in ['api-usage.jsonl','wire-receipts.jsonl']:
  if (p/name).exists():
   values=[json.loads(line) for line in (p/name).read_text().splitlines()]
   row[name]=dict(count=len(values),latest=values[-1])
 rows.append(row)
print(json.dumps(dict(at=time.time(),status=read(r/'status.json') if (r/'status.json').exists() else None,
 progress=read(r/'progress.json') if (r/'progress.json').exists() else None,rows=rows,
 logs={p.name:p.read_text()[-1800:] for p in (r/'logs').glob('*.log') if p.stat().st_size})))
'''

if __name__=='__main__':
    OUT.mkdir(parents=True,exist_ok=True)
    action=sys.argv[1]
    payload=dict(root=REMOTE,python=PYTHON)
    if action=='deploy':
        payload.update(client=(WORKSPACE/'SAGE/src/sage3/client.py').read_text(encoding='utf-8'),
            tests={name:(WORKSPACE/'SAGE/tests'/name).read_text(encoding='utf-8')
                   for name in ['test_sage3.py','test_request_layout.py']})
    response=run({'deploy':DEPLOY,'start':START,'status':STATUS}[action],json.dumps(payload),timeout=180 if action=='deploy' else 60)
    (OUT/(action+'.json')).write_text(response,encoding='utf-8')
    print(response)
