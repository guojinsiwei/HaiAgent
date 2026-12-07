import json,os,subprocess,sys,time
from pathlib import Path
R=Path(__file__).resolve().parent
from release_gate import verify
verify()
assert not (R/'start.json').exists(),'Existing queue retained'
with (R/'queue.log').open('a') as f:
    p=subprocess.Popen([sys.executable,'-u',str(R/'dispatch.py')],cwd=R,stdout=f,stderr=f,start_new_session=True,
        env=dict(os.environ,CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1'))
receipt=dict(pid=p.pid,time=time.time(),planned=150,total_budget_cny=1200,per_task_cny=8,priority='highest',cpu_only=True)
(R/'start.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
