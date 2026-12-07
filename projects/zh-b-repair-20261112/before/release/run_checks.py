"""Bounded zero-model regression runner with per-case durable results."""
from pathlib import Path
import os,json,subprocess,time,unittest,sys
R=Path(__file__).resolve().parent
env=dict(os.environ,PATH='/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/.venv/bin:'+os.environ['PATH'],PYTHONPATH=str(R/'source')+':'+str(R/'source/yz_source')+':'+str(R/'source/yz_source/tests'))
py='/data/share/lizh639/suz-osworld20-20261023/.venv/bin/python'
modules=['test_main_workflow_native','test_main_workflow_evaluation']
discover='import unittest,json;'+"print(json.dumps([x.id() for m in "+repr(modules)+" for c in unittest.defaultTestLoader.loadTestsFromName(m) for x in c]))"
names=json.loads(subprocess.check_output([py,'-c',discover],cwd=R/'source/yz_source',env=env,text=True))
results=[]
for name in names:
    start=time.time();log=R/('check-'+name+'.txt')
    with log.open('w') as out:
        p=subprocess.Popen([py,'-m','unittest',name,'-v'],cwd=R/'source/yz_source',env=env,stdout=out,stderr=subprocess.STDOUT,start_new_session=True)
        try:code=p.wait(timeout=50);status='pass' if code==0 else 'fail'
        except subprocess.TimeoutExpired:
            # This exact owned process group contains synthetic offline tests only.
            import signal
            os.killpg(p.pid,signal.SIGTERM);p.wait(timeout=10);status='timeout';code=p.returncode
    results.append(dict(name=name,status=status,code=code,seconds=time.time()-start,log=str(log)))
    (R/'CHECKS.json').write_text(json.dumps(results,indent=2))
print(json.dumps(results))
