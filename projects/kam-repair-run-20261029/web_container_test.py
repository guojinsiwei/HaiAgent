from pathlib import Path
import json,subprocess,time
N=Path('/data/share/lizh639/kam-repair-run-20261029')
log=N/'preflight-logs/web-container-regression.log'
cmd=['docker','run','--rm','--network','none','--runtime','runc','--cpus','2','--memory','2g','--label','owner=lizh639','--label','experiment=kam-repair-run-20261029','-e','CUDA_VISIBLE_DEVICES=','-e','NVIDIA_VISIBLE_DEVICES=void','-e','PYTHONPATH=/code:/code/tests','-v',str(N/'SUZ')+':/code:ro','-w','/code','suz-web-ocr-cpu:20261028','python','-m','unittest','test_engineering_repair','test_stream_transport','test_external_critic','test_reliable_execution','-v']
with log.open('w') as f:rc=subprocess.run(cmd,stdout=f,stderr=subprocess.STDOUT).returncode
receipt=dict(passed=rc==0,exit_code=rc,model_calls=0,cpu_only=True,log=str(log),time=time.time())
(N/'preflight-logs/web-container-regression.json').write_text(json.dumps(receipt,indent=2))
print(json.dumps(receipt));print(log.read_text()[-1600:]);raise SystemExit(rc)

