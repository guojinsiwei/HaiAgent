import json
from pathlib import Path
r=Path('/data/share/lizh639/zh-b-fullgraph-reset-20261112/B/osworld_verified')
def read(p):
 try:return json.loads(p.read_text())
 except:return {}
print('PROGRESS',json.dumps(read(r/'progress.json'))[:1200])
ep=r/'cases/evolution/a9f325aa-8c05-4e4f-8341-9e4358565f4f/episode'
for n in ['run-config.json','model-requests.jsonl','agent.jsonl','execution.json','method-start.json']:
 p=ep/n
 if p.exists():
  if n=='agent.jsonl':
   for s in p.read_text().splitlines():
    x=json.loads(s)
    if x.get('event') in ['collaboration_role_input','role_output','main_workflow_model_call']:print('EVENT',json.dumps(x)[:7000]);break
  else:print('SAMPLE',n,p.read_text()[:3000])
print('EPFILES',[p.name for p in ep.iterdir() if p.is_dir()]);print('MODELIO',[p.name for p in (ep/'model-io').glob('*')][:5])
for p in (ep/'model-io').glob('*'):
 print('IO_SAMPLE',p.name,p.read_text()[:4000]);break
rel=Path(read(r/'progress.json').get('executor_release','/data/share/lizh639/zh-fullgraph-paired-20261111/releases/v5-b-audit-20261112'))
print('RELEASE',rel)
for p in (rel/'source/yz_source').glob('**/*context*'):
 if p.is_file() and p.suffix in ['.mjs','.js','.py']:print('CTXFILE',p)
