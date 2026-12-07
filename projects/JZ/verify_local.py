"""Run only offline regressions; records source identity and complete output logs."""
from pathlib import Path
import hashlib,json,os,subprocess,sys,time
r=Path(__file__).resolve().parent;out=r/'artifacts';out.mkdir(exist_ok=True)
tmp=r/'.test-tmp';tmp.mkdir(exist_ok=True)
env=dict(os.environ,TEMP=str(tmp),TMP=str(tmp),PYTHONIOENCODING='utf-8')
deps=r.parent/'KM-critic-evidence-repair-20261029'/'.test-deps'
if deps.is_dir():env['PYTHONPATH']=str(deps)+os.pathsep+env.get('PYTHONPATH','')
def lock():
    return json.loads(subprocess.check_output(['node','cli.mjs','lock'],cwd=r,env=env,text=True,encoding='utf-8'))
before=lock();(out/'source-lock.json').write_text(json.dumps(before,indent=2)+'\n',encoding='utf-8')
groups=[('management',['node','--test',*[str(p.relative_to(r)) for p in sorted((r/'tests').glob('*.test.mjs'))]]),
        ('runtime',['node','--test',*[str(p.relative_to(r)) for p in sorted((r/'yz_source/tests').glob('*.test.mjs'))]]),
        ('python-management',[sys.executable,'-B','-m','unittest','discover','-s','tests','-p','test_*.py']),
        ('python-regression',[sys.executable,'-B','yz_source/scripts/test_offline_windows.py']),
        ('python-bridge',[sys.executable,'-B','tests/bridge_smoke.py'])]
results=[]
for name,cmd in groups:
    path=out/('final-'+name+'-tests.log');started=time.time()
    with path.open('w',encoding='utf-8') as stream:
        process=subprocess.run(cmd,cwd=r,env=env,stdout=stream,stderr=subprocess.STDOUT,timeout=300)
    result={'group':name,'exit_code':process.returncode,'seconds':round(time.time()-started,2),
            'log':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    results.append(result);print(json.dumps(result),flush=True)
after=lock()
status={'source_unchanged':before['sha256']==after['sha256'],'runtime_sha256':after['sha256'],
        'real_model_calls':0,'gui_actions':0,'deployed':False,'groups':results,
        'all_passed':all(x['exit_code']==0 for x in results) and before['sha256']==after['sha256']}
(out/'LOCAL-VALIDATION.json').write_text(json.dumps(status,indent=2)+'\n',encoding='utf-8')
print(json.dumps({'all_passed':status['all_passed'],'source_unchanged':status['source_unchanged']}))
sys.exit(0 if status['all_passed'] else 1)
