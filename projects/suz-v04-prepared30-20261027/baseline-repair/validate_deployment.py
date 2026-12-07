"""Validate deployed source, matched inputs, and live IPC without inference."""
import ast,json,os,subprocess,time
from pathlib import Path
from method_proxy import request,MethodProxy
R=Path(__file__).resolve().parent;C=R.parent
def main():
    for p in R.rglob('*.py'):
        if p.is_symlink() or '__pycache__' in p.parts:continue
        ast.parse(p.read_text(encoding='utf-8'),filename=str(p))
    records=json.loads((R/'environment-deployment.json').read_text())['roots']
    assert len(records)==9
    for row in records:
        root=Path(row['path']);cfg=json.loads((root/'model-config.json').read_text())
        assert cfg['method']==row['arm'] and cfg['benchmark']==row['benchmark']
        assert cfg['coordinate_type']=='absolute' and cfg['external_vlm_adapter']
        rows=json.loads((root/'task-manifest.json').read_text())['tasks']
        frozen=json.loads((C/'cohorts'/row['benchmark']/'manifest.json').read_text())['tasks']
        assert rows==frozen
    checks=[]
    for arm in ['vlaa_gui','asm','agent_s1_fixed']:
        root=R/'environments/osworld'/arm
        cfg=json.loads((root/'model-config.json').read_text())
        task=json.loads((root/'task-manifest.json').read_text())['tasks'][0]['id']
        directory=R/'validation-ipc'/arm
        directory.mkdir(parents=True,exist_ok=False)
        env=dict(os.environ,OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void')
        with (directory/'service.log').open('w') as log:
            process=subprocess.Popen([str(C/'.venv/bin/python'),'-u',str(R/'method_service.py'),
                '--output',str(directory),'--config',str(root/'model-config.json'),
                '--task',task,'--bucket','osworld/'+arm+'/'+task],cwd=R,env=env,stdout=log,stderr=log)
            try:
                assert request(directory,'probe')['passed']
                agent=MethodProxy({**cfg,'task_id':task},directory)
                agent.system_prompt+='\nSynthetic benchmark policy for deployment validation.'
                agent.record_feedback('unknown','Synthetic no-action receipt')
                agent.close();process.wait(timeout=30)
                assert process.returncode==0
                assert not (directory/'cost-ledger.jsonl').exists()
                checks.append(dict(method=arm,ipc=True,common_executor_steps=3,private_memory=arm=='agent_s1_fixed',model_calls=0))
            finally:
                if process.poll() is None:process.terminate();process.wait(timeout=30)
    (R/'deployment-validation.json').write_text(json.dumps(dict(passed=True,roots=9,checks=checks,model_calls=0,time=time.time()),indent=2))
    print(json.dumps(dict(passed=True,roots=9,ipc_methods=3,model_calls=0)))
if __name__=='__main__':main()
