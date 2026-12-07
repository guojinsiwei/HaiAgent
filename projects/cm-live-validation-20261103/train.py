"""One real post-task reflection; preserves the original terminal source."""
import json
import hashlib
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT/'runtime'/'yz_source'))
from python.runtime import MeteredClient
from python.collaboration_learning import learn_from_task

auth = json.loads((ROOT/'authorization.json').read_bytes())
assert auth['learning_budget_cny'] + auth['background_budget_cny'] == auth['total_budget_cny'] == 10
source = ROOT/'training-source'
manifest = json.loads((source/'manifest.json').read_bytes())
for name, expected in manifest['files'].items():
    assert hashlib.sha256((source/name).read_bytes()).hexdigest() == expected, name
snapshot = json.loads((source/'controller.json').read_bytes())
cfg = json.loads((ROOT/'learning-config.json').read_bytes())
for key in ('provider_key_file','context_evolution','harness_evolution',
            'collaboration_registry','collaboration_evolution','collaboration_source_sha256'):
    cfg.pop(key, None)
cfg.update(allow_live=True, monetary_limits_disabled=False, task_id=snapshot['taskId'],
           budget_cny=auth['learning_budget_cny'],max_requests=2,max_seconds=1200,
           request_timeout=900,first_response_timeout=600,stream_idle_timeout=300,
           transport_recoveries=0, api_key_env='SUZ_API_KEY',
           provider_hold_file=str(ROOT/'provider-hold.json'),
           collaboration_learning={'enabled':True,'registry_dir':str(ROOT/'registry'),
                                    'max_input_chars':80000,'max_output_tokens':4096})
out = ROOT/'learning-r2'
out.mkdir(exist_ok=True)
audit = out/'agent.jsonl'
if not audit.exists():shutil.copyfile(source/'agent.jsonl',audit)
else:assert audit.read_bytes() == (source/'agent.jsonl').read_bytes()
(out/'run-config.json').write_text(json.dumps(cfg,ensure_ascii=False,indent=2)+'\n')
meter = MeteredClient(cfg,out)
result = None
try:
    result = learn_from_task(cfg,out,meter,snapshot,
          node='/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/.venv/bin/node')
finally:
    receipt={'result':result,'calls':len(meter.calls),'accounted_cny':meter.spent,
             'settled':all(c['status'] in ('settled','not_sent') for c in meter.calls.values()),
             'runtime_source':str(ROOT/'runtime'),'budget_cny':auth['learning_budget_cny']}
    (out/'receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(receipt,ensure_ascii=False))
