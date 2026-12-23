"""Verify every public dependency read in an unprivileged offline container."""
import os,json,hashlib,sys,subprocess as sp
from pathlib import Path

def validate():
    import requests
    import offline_resource
    import swebench.harness.test_spec.python as helpers
    requests.adapters.HTTPAdapter.send=offline_resource.resource
    rows=json.loads(Path('/opt/dependency-cache/versions.json').read_bytes())['targets']
    for task,r in rows.items():
        repo=task.rsplit('-',1)[0].replace('__','/')
        os.environ['OFFLINE_SWE_REPO']=repo
        item=dict(repo=repo,**r)
        if repo=='pydata/xarray':
            assert helpers.get_environment_yml(item,'testbed')
        if repo=='pylint-dev/pylint':
            assert helpers.get_requirements(item)
    print('Exact dependency checks passed:',len(rows),flush=True)
if __name__=='__main__':
    if sys.argv[1:]==['check']:
        sys.path.insert(0,'/opt')
        validate()
    else:
        base=Path(__file__).resolve().parent
        sp.run(['docker','run','--rm','-i','--pull','never','--read-only','--network','none',
                '--mount','type=bind,source=/mnt/data3/surf3/swev-delta-r43-20261215/parser,target=/opt/paired-parser,readonly',
                '--mount','type=bind,source='+str(base/'dependency-cache')+',target=/opt/dependency-cache,readonly',
                '--mount','type=bind,source='+str(base/'offline_resource.py')+',target=/opt/offline_resource.py,readonly',
                '--tmpfs','/logs:rw,nosuid,nodev,size=8m,mode=1777','--tmpfs','/tmp:rw,nosuid,nodev,size=16m,mode=1777',
                '--cap-drop','ALL','--user',str(os.getuid())+':'+str(os.getgid()),
                '--security-opt','no-new-privileges','--memory','768m','--cpus','1','--pids-limit','48',
                '-e','OPENBLAS_NUM_THREADS=1','-e','OMP_NUM_THREADS=1','python:3.12-slim','/opt/paired-parser/python/bin/python3','-IB','-','check'],
               input=Path(__file__).read_bytes(),check=True,timeout=90)

