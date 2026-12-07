"""Two tiny no-task-text/no-image requests, charged to one authorized repair bucket."""
import json,pathlib,sys,time,sqlite3
P=pathlib.Path('/data/share/lizh639');C=P/'gui-methods-transport-r2-20261027';F=C/'opencua-r1';sys.path.insert(0,str(F))
from infra.runtime import MeteredClient
out=C/'validation/provider-canary';out.mkdir(parents=True,exist_ok=True)
assert not (out/'cost-ledger.jsonl').exists(),'Do not repeat a paid canary'
cfg=json.loads((F/'environments/osworld/asm/model-config.json').read_text());cfg['shared_budget']=dict(path=str(C/'accounting/budget.sqlite'),bucket='osworld/asm/3720f614-37fd-4d04-8a6b-76f54f8c222d',total_limit_cny=5760,bucket_limit_cny=8)
client=MeteredClient(cfg,out);rows=[]
for stream in [True,False]:
 payload=dict(model=cfg['solver_model'],messages=[dict(role='user',content='Reply with exactly OK.')],max_tokens=8192,temperature=0,reasoning_effort='low',stream=stream)
 text=client._complete_once('engineering-wire-canary',payload)
 rows.append(dict(stream_requested=stream,returned_nonempty=bool(text.strip()),calls=len(client.calls),accounted_cny=client.spent))
receipt=dict(passed=all(x['returned_nonempty'] for x in rows),requests=len(client.calls),accounted_cny=client.spent,all_calls_in_original_task_budget=True,no_task_hints=True,no_images=True,no_gui_actions=True,checks=rows,time=time.time())
(out/'receipt.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
