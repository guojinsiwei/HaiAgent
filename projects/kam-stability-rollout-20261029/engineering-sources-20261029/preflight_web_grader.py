"""Official positive/negative grading fixture; no inference or evaluation-task hints."""
import json,sys,time
from pathlib import Path
R=Path(__file__).resolve().parent;B=R.parent/'opencua-baseline-516-20261026'
sys.path.append(str(B))
from repair1.grading_compat import install
install()
from webarena_verified import WebArenaVerified
commit=json.loads((B/'web-commit.json').read_text())['sha']
source=B/'verified-source'/('webarena-verified-'+commit)
wa=WebArenaVerified(config=source/'examples/configs/config.demo.json')
folder=source/'examples/agent_logs/demo/108'
positive=wa.evaluate_task(task_id=108,agent_response=folder/'agent_response.json',network_trace=folder/'network.har')
negative=wa.evaluate_task(task_id=108,agent_response={'task_type':'RETRIEVE','status':'SUCCESS','retrieved_data':[]},network_trace=folder/'network.har')
assert positive.score==1 and negative.score==0
result=dict(passed=True,model_calls=0,upstream_commit=commit,positive=positive.model_dump(mode='json'),negative=negative.model_dump(mode='json'),time=time.time())
(R/'environments/webarena_verified/grader-ready.json').write_text(json.dumps(result,indent=2))
print('OFFICIAL_GRADER_POSITIVE_AND_NEGATIVE_PASSED',flush=True)
