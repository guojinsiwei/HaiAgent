"""Deploy the matched experiment without changing existing runs or the meter."""
import json
from pathlib import Path
from server_command import run

LOCAL=Path(__file__).resolve().parents[1]
OUT=LOCAL/'runs/matched93-20261125'
REMOTE='/data/share/lizh639/sage-v4-v5-matched93-20261125'
files={}
for p in (LOCAL/'src/sage5').glob('*.py'):
    files['src/sage5/'+p.name]=p.read_text(encoding='utf-8')
for p in (LOCAL/'tests').glob('test_*.py'):
    files['tests/'+p.name]=p.read_text(encoding='utf-8')
for name in ('regression.py','matched_learning.py','test_matched_learning.py'):
    files[name]=(LOCAL/'experiments'/name).read_text(encoding='utf-8')
files['matched-plan.json']=(OUT/'matched-plan.json').read_text(encoding='utf-8')
files['default-workflow.json']=(LOCAL/'default-workflow.json').read_text(encoding='utf-8')

code='''import pathlib,json,sys,hashlib,subprocess,os
r=pathlib.Path("/data/share/lizh639/sage-v4-v5-matched93-20261125")
old=pathlib.Path("/data/share/lizh639/sage-v5-learning6-20261125")
b=pathlib.Path("/data/share/lizh639/sage-frozen-extension30-20261125")
data=json.load(sys.stdin)
assert not r.exists(), 'Deployment already exists; inspect before changing it'
r.mkdir()
for name,text in data.items():
 p=r/name; assert p.resolve().is_relative_to(r);p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text)
(r/'shared_gui.py').write_bytes((old/'shared_gui.py').read_bytes())
config=json.loads((old/'deployment.json').read_text());plan=json.loads((r/'matched-plan.json').read_text())
config.update(selection='91 original learning tasks plus two explicitly authorized non-Drive replacements; matched v4/v5',
 v4_graph=plan['initial']['v4'],learning=True,jobs=[],seed=2302)
(r/'deployment.json').write_text(json.dumps(config,indent=2))
pins={p:h for p,h in json.loads((old/'deployment-pins.json').read_text()).items() if not p.startswith(str(old)+'/')}
for p,h in pins.items():assert hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()==h,p
for p in r.rglob('*'):
 if p.is_file():pins[str(p)]=hashlib.sha256(p.read_bytes()).hexdigest()
(r/'deployment-pins.json').write_text(json.dumps(pins,indent=2))
for d in ('logs','jobs','workers','request-holds','rounds'): (r/d).mkdir()
py='/data/share/lizh639/sage-3.0.3-zhb186-20261120/.venv/bin/python'
env=dict(os.environ,PYTHONPATH=str(r/'src')+':'+str(b/'SAGE/src')+':'+str(r))
checks=[]
for argv in ([py,'-m','unittest','discover','-s',str(r/'tests'),'-v'],
             [py,str(r/'test_matched_learning.py'),'-v'],
             [py,str(r/'matched_learning.py'),'--check']):
 p=subprocess.run(argv,cwd=r,env=env,capture_output=True,text=True,timeout=90)
 checks.append(dict(argv=argv,returncode=p.returncode,stdout=p.stdout,stderr=p.stderr))
(r/'VERIFIED.json').write_text(json.dumps(checks,indent=2))
(r/'budget-before.json').write_bytes((b/'budget-state.json').read_bytes())
print(json.dumps(dict(root=str(r),checks=checks,old_learning_status=json.loads((old/'status.json').read_text()),
 old_learning_jobs=len(list((old/'jobs').glob('*.json')))),indent=2))
'''
result=run(code,json.dumps(files),timeout=140)
(OUT/'DEPLOYED.json').write_text(result,encoding='utf-8')
print(result)
