from pathlib import Path
import base64,json,subprocess
code=r'''
from pathlib import Path
import json,sqlite3,collections,hashlib
home=Path('/mnt/sdb/home/lizh639');root=home/'tb2-hld-v8-v91-paired20-20261023'
h=json.loads((root/'health.json').read_text());rows=[]
for r in h['rows']:
 result=r.get('result',{});trial=Path(result.get('trial','/nonexistent'))
 reward=trial/'verifier/reward.txt';native=trial/'result.json'
 grade=reward.read_text().strip() if reward.exists() else None
 if grade is None and native.exists():grade=json.loads(native.read_text()).get('verifier_result',{}).get('rewards',{}).get('reward')
 rows.append({'task':r['task'],'arm':r['arm'],'job':r['job'],'state':r['state'],'summary_reward':result.get('reward'),'official_reward':grade,'trial':str(trial),'usage':result.get('usage'), 'exception':result.get('exception_type')})
versions=[]
for folder in home.iterdir():
 if not folder.is_dir() or not any(x in folder.name.lower() for x in ['hld','longcli','v9']):continue
 for pattern in ['bundle/*/package.json','candidate/package.json','frozen-v9/package.json','package.json']:
  for package in folder.glob(pattern):
   try:p=json.loads(package.read_text())
   except Exception:continue
   if 'hld' in str(package).lower() or 'kz' in p.get('name',''):
    f=package.parent/'src/full-integration.mjs'
    versions.append({'path':str(package),'name':p.get('name'),'version':p.get('version'),'integration_sha256':hashlib.sha256(f.read_bytes()).hexdigest() if f.exists() else None})
con=sqlite3.connect('file:'+str(root/'spending.sqlite')+'?mode=ro',uri=True)
columns=[r[1] for r in con.execute('pragma table_info(calls)')]
costs=list(con.execute('select job,state,count(*),sum(actual),sum(reserved) from calls group by job,state'))
print(json.dumps({'rows':rows,'versions':versions,'ledger_columns':columns,'ledger_by_job_state':costs,'source_lock':json.loads((root/'algorithm-source-lock.json').read_text())}))
'''
cmd="python3 -c \"import base64;exec(base64.b64decode('"+base64.b64encode(code.encode()).decode()+"'))\""
r=subprocess.run(['ssh','-T','-o','BatchMode=yes','-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236',cmd],capture_output=True,text=True,timeout=90)
if r.returncode:raise RuntimeError(r.stderr[-1500:])
d=json.loads(r.stdout);(Path(__file__).resolve().parents[1]/'verification/server-v9-verified.json').write_text(json.dumps(d,indent=2),encoding='utf-8')
for arm in ['hld-old','hld-new']:
 rows=[r for r in d['rows'] if r['arm']==arm]
 print(json.dumps({'arm':arm,'n':len(rows),'official_passed':sum(str(r['official_reward']) in ['1','1.0'] for r in rows),'missing':sum(r['official_reward'] is None for r in rows),'requests':sum((r.get('usage') or {}).get('requests',0) for r in rows),'tokens':sum(sum((r.get('usage') or {}).get(k,0) for k in ['inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens']) for r in rows)}))
print(json.dumps({'versions':d['versions']}))
