"""One isolated controller process per trial; services only that trial's IPC."""
import argparse,base64,json,os,time,traceback
from pathlib import Path
from adapters.methods import MethodAgent
from adapters.runtime_preflight import verify_runtime

R=Path(__file__).resolve().parent;C=R.parent
def main():
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);p.add_argument('--config',required=True)
    p.add_argument('--bucket',required=True);p.add_argument('--task',required=True);a=p.parse_args()
    output=Path(a.output);cfg=json.loads(Path(a.config).read_text());agent=None
    cfg.update(shared_budget=dict(path=str(C/'accounting/budget.sqlite'),bucket=a.bucket,total_limit_cny=5760,bucket_limit_cny=8),
               fixed_memory_path=str(R/'fixed-memory'))
    os.environ[cfg.get('api_key_env','SUZ_API_KEY')]=(C/'secrets/api-key').read_text().strip()
    deadline=time.monotonic()+12000
    while not output.exists() and time.monotonic()<deadline:time.sleep(.2)
    if not output.exists():return
    area=output/'method-ipc';area.mkdir(exist_ok=True)
    try:
        while time.monotonic()<deadline:
            pending=[p for p in area.glob('*.request.json') if not p.with_name(p.name.replace('.request.','.response.')).exists()]
            for path in sorted(pending):
                request=json.loads(path.read_text());op=request['op'];stop=False
                try:
                    if op=='probe':
                        verify_runtime(output);value=dict(passed=True,model_calls=0)
                    elif op=='init':
                        assert agent is None
                        expected={a.task,'webarena-'+a.task}
                        assert request['task_id'] in expected,'Wrong trial task'
                        cfg.update(task_id=request['task_id'],max_steps=request['max_steps'])
                        assert 0<cfg['max_steps']<=1000
                        agent=MethodAgent(cfg,output)
                        value=dict(max_steps=agent.max_steps,system_prompt=agent.system_prompt)
                    elif op=='set_prompt':
                        assert agent is not None
                        assert request['value'].startswith(agent.system_prompt),'Only benchmark policy append allowed'
                        agent.system_prompt=request['value'];value={}
                    elif op=='predict':
                        raw,actions,info=agent.predict(request['instruction'],{'screenshot':base64.b64decode(request['screenshot'])})
                        value=dict(raw=raw,actions=actions,info=info,spent=agent.client.spent,
                                   calls=len(agent.client.calls),stopped=agent.stopped)
                    elif op=='feedback':agent.record_feedback(request['status'],request['message']);value={}
                    elif op=='close':
                        if agent:agent.close()
                        value={};stop=True
                    else:raise ValueError('Unknown IPC operation')
                    reply=dict(ok=True,value=value)
                except Exception as exc:
                    reply=dict(ok=False,error=type(exc).__name__+': '+str(exc)[:700])
                    (output/'method-service-error.txt').write_text(traceback.format_exc())
                target=path.with_name(path.name.replace('.request.','.response.'));tmp=target.with_suffix('.tmp')
                tmp.write_text(json.dumps(reply,ensure_ascii=False,default=str));tmp.replace(target)
                if stop:return
            time.sleep(.1)
    finally:
        if agent:agent.close()
        (area/'service-exited.json').write_text(json.dumps(dict(time=time.time())))

if __name__=='__main__':main()
