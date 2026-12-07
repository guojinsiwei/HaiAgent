"""Read-only task environment checks on the named second container. No API calls."""
from collections import Counter
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

ROOT=Path('/mnt/lizh639/BestFGS-compare-v3')
sys.path.insert(0,str(ROOT))
from benchmark_runtime import atomic_write_json
from swe_batch import MODULES,load_plan
from run_comparison import check_prepared

if platform.node()!='lizh639-8e64':
    raise SystemExit('Expected the second notebook, lizh639-8e64')
frozen=Path('/mnt/lizh639/bestfgs-runs/swe100-reserve-v2/frozen')
plan=load_plan(frozen/'task-plan.json')
report={'hostname':platform.node(),'checked_at':datetime.now(timezone.utc).isoformat(),
        'plan_sha256':plan['plan_sha256'],'count':plan['count'],'checks':[], 'model_calls':0}
for name in ('cpu.max','memory.max'):
    p=Path('/sys/fs/cgroup')/name
    report[name]=p.read_text().strip() if p.exists() else None
packages=['build-essential','gfortran','pkg-config','libfreetype6-dev','libpng-dev','libqhull-dev',
          'libmemcached-dev','libffi-dev','libssl-dev','locales','git','graphviz']
report['system_packages']={}
for name in packages:
    p=subprocess.run(['dpkg-query','-W','-f=${Status} ${Version}',name],capture_output=True,text=True)
    report['system_packages'][name]=p.stdout.strip() if p.returncode==0 else 'MISSING'

with tempfile.TemporaryDirectory(prefix='bestfgs-second-notebook-check-') as scratch:
    for i,task in enumerate(plan['tasks'],1):
        identity=task['instance_id']
        directory=frozen/'prepared'/identity
        data=json.loads((directory/'ready.json').read_text())
        row={'id':identity,'status':'ok'}
        try:
            check_prepared(data,{'seed_sha256':data['seed_sha256'],
                           'pip_freeze_sha256':hashlib.sha256((directory/'pip-freeze.txt').read_bytes()).hexdigest()})
            seed=Path(data['workspace'])
            env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',PYTHONPATH=os.pathsep.join(map(str,(seed/'src',seed/'lib',seed))),
                     OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MPLBACKEND='Agg')
            code='import importlib,os; m=importlib.import_module('+repr(MODULES[task['repo']])+'); p=os.path.realpath(m.__file__); root=os.path.realpath('+repr(str(seed))+'); assert os.path.commonpath([p,root])==root; print(p)'
            p=subprocess.run([data['task_python'],'-B','-c',code],cwd=scratch,env=env,capture_output=True,text=True,timeout=90)
            if p.returncode:
                raise RuntimeError((p.stderr or p.stdout)[-1400:])
            row['source_file']=p.stdout.strip()
        except Exception as exc:
            row.update(status='error',error=str(exc))
        report['checks'].append(row)
        print(f'[{i}/{len(plan["tasks"])}] {identity}: {row["status"]}',flush=True)
report['counts']=dict(Counter(row['status'] for row in report['checks']))
output=Path('/mnt/lizh639/notebook-checks')/('second-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
atomic_write_json(output,report)
print('REPORT',output,flush=True)
print('COUNTS',json.dumps(report['counts']),flush=True)
raise SystemExit(0 if report['counts'].get('ok')==plan['count'] else 2)
