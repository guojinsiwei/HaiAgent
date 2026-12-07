"""One explicit native protocol repair, retaining original ledger and source."""
from pathlib import Path
import sys,json,traceback
R=Path(__file__).resolve().parent;RT=R/'runtime-r6';out=R/'workflow-efficiency-r6'
sys.path.insert(0,str(RT/'yz_source'))
from python.runtime import MeteredClient
from python.collaboration_learning import _one_protocol_repair,_protocol_diagnostics,_write,validate_learning_config
read=lambda n:json.loads((out/n).read_bytes())
assert read('result.json')['error_type']=='LearningProtocolError'
assert not (out/'repair-attempt.json').exists()
cfg=read('run-config.json');assert cfg['max_requests']==1
# Explicit second request is a repair allowance. Global/bucket money and prior ledger remain intact.
cfg['max_requests']=2
_write(out/'repair-run-config.json',cfg)
client=MeteredClient(cfg,out)
snapshot=read('source.json');data=read('input.json');original=read('request.json')
output=(out/'response.txt').read_text()
errors=_protocol_diagnostics(output,data,snapshot,str(RT/'cli.mjs'))
assert errors
try:
    result=_one_protocol_repair(cfg,validate_learning_config(cfg),out,client,snapshot,data,original,output,errors,
        '/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/.venv/bin/node',None)
except BaseException as error:
    traceback.print_exc();result={'status':'failed','error_type':type(error).__name__,'error':str(error)}
_write(out/'repair-result.json',result);print(json.dumps(result))
