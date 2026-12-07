"""Independent v6 deployment; never mutate another method's package or results."""
import json
from pathlib import Path
from server_command import run

LOCAL=Path(__file__).resolve().parents[1]
OUT=LOCAL/'runs/learning93-20261125'
files={}
for p in (LOCAL/'src/sage6').glob('*.py'):
    files['src/sage6/'+p.name]=p.read_text(encoding='utf-8')
for p in (LOCAL/'tests').glob('test_*.py'):
    files['tests/'+p.name]=p.read_text(encoding='utf-8')
for name in ('runner.py','campaign.py'):
    files[name]=(LOCAL/'experiments'/name).read_text(encoding='utf-8')
for name in ('default-workflow.json','README.txt','SOURCE-LINEAGE.json','pyproject.toml'):
    files[name]=(LOCAL/name).read_text(encoding='utf-8')
files['learning-plan.json']=(OUT/'learning-plan.json').read_text(encoding='utf-8')
code='''import pathlib,json,sys,hashlib,subprocess,os
r=pathlib.Path('/data/share/lizh639/sage-v6-learning93-20261125')
reference=pathlib.Path('/data/share/lizh639/sage-v4-v5-matched93-20261125')
b=pathlib.Path('/data/share/lizh639/sage-frozen-extension30-20261125')
data=json.load(sys.stdin)
assert not r.exists(),'Existing deployment retained; inspect before mutation'
protected={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in reference.rglob('*.py') if '/src/' in str(p)}
r.mkdir()
for name,value in data.items():
 p=r/name;assert p.resolve().is_relative_to(r);p.parent.mkdir(parents=True,exist_ok=True);p.write_text(value)
(r/'shared_gui.py').write_bytes((reference/'shared_gui.py').read_bytes())
config=json.loads((reference/'deployment.json').read_text())
config.pop('v4_graph',None);config.pop('jobs',None)
config.update(environment_seed=0,seed=2302,task_concurrency=4,cumulative_budget_limits=None,
 method='SAGE_v6',selection='Same 93 training IDs and validation/test split as matched v4/v5',
 budget_authorization='User cancelled cumulative budget limits and authorized independent v6 learning.')
(r/'deployment.json').write_text(json.dumps(config,indent=2,ensure_ascii=False))
pins={p:h for p,h in json.loads((reference/'deployment-pins.json').read_text()).items() if p.startswith(str(b)+'/')}
for p,h in pins.items():assert hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()==h,p
for p in r.rglob('*'):
 if p.is_file():pins[str(p)]=hashlib.sha256(p.read_bytes()).hexdigest()
(r/'deployment-pins.json').write_text(json.dumps(pins,indent=2))
for name in ('jobs','logs','workers','request-holds','rounds'):(r/name).mkdir()
py='/data/share/lizh639/sage-3.0.3-zhb186-20261120/.venv/bin/python'
env=dict(os.environ,PYTHONPATH=str(r/'src')+':'+str(r))
checks=[]
for argv in ([py,'-m','unittest','discover','-s',str(r/'tests'),'-v'],[py,str(r/'campaign.py'),'--check']):
 p=subprocess.run(argv,cwd=r,env=env,capture_output=True,text=True,timeout=90)
 checks.append(dict(argv=argv,returncode=p.returncode,stdout=p.stdout,stderr=p.stderr))
assert all(hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()==h for p,h in protected.items())
(r/'VERIFIED.json').write_text(json.dumps(checks,indent=2))
receipt=dict(root=str(r),checks=checks,v5_source_unchanged=True,training=93,task_concurrency=4,shared_api_slots=15)
(r/'DEPLOYED.json').write_text(json.dumps(receipt,indent=2))
print(json.dumps(receipt,indent=2))
'''
result=run(code,json.dumps(files),timeout=140)
(OUT/'DEPLOYED.json').write_text(result,encoding='utf-8')
print(result)
