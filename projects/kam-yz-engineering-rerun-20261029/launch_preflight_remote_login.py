from pathlib import Path
import json,os,subprocess,time
N=Path('/data/share/lizh639/kam-yz-login-repair-20261030');P=N.parent
PY=P/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
assert not (N/'preflight-processes.json').exists()
temporary=N/'control/preflight-temporary';temporary.mkdir(parents=True,exist_ok=True)
env=dict(os.environ,TMPDIR=str(temporary),TMP=str(temporary),TEMP=str(temporary),PATH=str(PY.parent)+':'+os.environ.get('PATH',''),CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',PYTHONPATH=str(P/'private-network-ipam-r7-20261028'),SUZ_PRIVATE_IPAM='1')
jobs=json.loads((N/'jobs.json').read_text());selected={}
for b in ('osworld','webarena_verified'):
    for i,j in enumerate(jobs):
        if j['benchmark']!=b:continue
        if b=='webarena_verified':
            rows=json.loads((N/'environments'/b/'task-manifest.json').read_text())['tasks'];row=next(r for r in rows if r['id']==j['task'])
            if json.loads((N/'environments'/b/row['path']).read_text())['sites']!=['reddit']:continue
        selected[b]=i;break
result={}
for b,i in selected.items():
    with (N/'preflight-logs'/(b+'.log')).open('a') as log:
        proc=subprocess.Popen([str(PY),'-u',str(N/'run_job.py'),'--job',str(i),'--preflight'],cwd=N,env=env,stdout=log,stderr=log,start_new_session=True)
    result[b]={'pid':proc.pid,'job':i,'started':time.time()}
(N/'preflight-processes.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))

