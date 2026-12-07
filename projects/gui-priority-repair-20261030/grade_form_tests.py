from pathlib import Path
import json,sys,copy
from urllib.parse import urlsplit
P=Path('/data/share/lizh639');D=P/'gui-priority-repair-20261030';sys.path.append(str(P/'opencua-baseline-516-20261026'))
from repair1.grading_compat import install
install()
from webarena_verified import WebArenaVerified
from webarena_verified.types.config import WebArenaVerifiedConfig
rows=json.loads((P/'five-method-score-audit-20261030-133934/rows-final.json').read_text())
source=Path(next(r['source'] for r in rows if r['method']=='YZ' and r['task']=='690' and r['benchmark']=='webarena_verified'))
cfg=json.loads((source/'grader-config.json').read_text())
cfg['test_data_file']=str(P/'opencua-matched100-20261030/webarena-verified-full.json')
grades={}
for name,expected in [('correct',1),('incorrect',0),('submitted',0)]:
 out=D/'browser-tests'/name
 url=urlsplit(json.loads((out/'network.har').read_text())['log']['entries'][0]['request']['url'])
 cfg['environments']['__SHOPPING__']['urls']=[url.scheme+'://'+url.netloc]
 # Test-only fixture uses the original valid final response schema; never passed to agents.
 result=WebArenaVerified(config=WebArenaVerifiedConfig.model_validate(cfg)).evaluate_task(task_id=690,agent_response=source/'agent_response.json',network_trace=out/'network.har').model_dump(mode='json')
 (D/('form-'+name+'-official-eval.json')).write_text(json.dumps(result,indent=2));grades[name]=result['score']
 assert result['score']==expected,(name,result)
(D/'form-official-tests.json').write_text(json.dumps(dict(passed=True,model_calls=0,grades=grades),indent=2))
print(grades)
