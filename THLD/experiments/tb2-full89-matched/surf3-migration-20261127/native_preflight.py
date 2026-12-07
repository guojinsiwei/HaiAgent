from pathlib import Path
import json,os,time,subprocess
r=Path(__file__).resolve().parent
protocol=json.loads((r/'ready.json').read_text())
first=protocol['tasks'][0]
os.environ['THLD_BENCH_ROOT']=first['base']
os.environ['PATH']=str(r/'tools')+':'+os.environ['PATH']
assert 'THLD_MODEL_KEY' not in os.environ
import worker
worker.PREFLIGHT='migration-native-preflight-05'
# Run the same native preparation without occupying a production attempt.
worker.save_state=lambda *a,**kw:None
result=worker.prepare(first['task'],first)
trial=Path(result['trial'])
life=json.loads((trial/'lifecycle.json').read_text())
assert life['stage']=='cleanup_succeeded' and not life.get('failures')
assert json.loads((trial/'verifier/proxy-migration.json').read_text())['cleanup_verified'] is True
output=(trial/'verifier/test-stdout.txt').read_text()
assert 'Setting up vim ' in output and 'Failed to fetch' not in output,'Native system dependencies must install successfully'
assert not list((trial/'agent').rglob('requests.jsonl'))
proof=dict(verified=True,system_dependencies_verified=True,time=time.time(),paid_calls=0,task=first['task'],result=result,lifecycle=life['stage'])
(r/'NATIVE-PREFLIGHT.json').write_text(json.dumps(proof,indent=2));print(json.dumps(proof),flush=True)
