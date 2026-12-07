"""Single launch or read-only status for the frozen V8 pilot."""
from pathlib import Path
import base64,json,subprocess,sys
root='/mnt/sdb/home/lizh639/tb2-hld-v8-random5-20261201-r1'
status=r'''
from pathlib import Path
import json
root=Path(ROOT)
path=root/'health.json';h=json.loads(path.read_text()) if path.exists() else {}
rows=[]
for r in h.get('rows',[]):
 result=r.get('result',{});usage=result.get('usage') or {};live=list((root/'jobs'/r['job']).glob('*/agent/live'))
 if live and (live[0]/'shared-state.json').exists():usage=json.loads((live[0]/'shared-state.json').read_text())
 rows.append({'task':r['task'],'state':r['state'],'preflight_ok':r.get('preflight_ok',False),'reward':result.get('reward'),'reason':result.get('reason'),'requests':usage.get('requests',0),'tools':usage.get('tools',0),'tokens':sum(usage.get(k,0) for k in ['inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens']),'unknown':usage.get('unknownUsageRequests',0)})
print(json.dumps({'state':h.get('state'),'updated':h.get('updated_utc'),'summary':h.get('summary'),'active':h.get('active'),'spending':h.get('spending'),'rows':rows}))
'''
diagnose=r'''
from pathlib import Path
import json
root=Path(ROOT)
for p in root.glob('preflight/*/*/exception.txt'):
 print(str(p));print(p.read_text(errors='replace')[-6000:])
for p in root.glob('preflight/*/*/result.json'):
 d=json.loads(p.read_text());e=d.get('exception_info')
 if e:print(json.dumps({'trial':str(p.parent),'exception':e}))
'''
launch=r'''
from pathlib import Path
import json,subprocess,sys
root=Path(ROOT)
assert not (root/'launch-once.marker').exists()
data=sys.stdin.read()
r=subprocess.run([str(root/'venv/bin/python'),str(root/'campaign.py'),'--launch'],input=data,cwd=root,capture_output=True,text=True,timeout=60)
key=json.loads(data)['key'];print((r.stdout+r.stderr).replace(key,'[redacted]'));raise SystemExit(r.returncode)
'''
code='ROOT='+repr(root)+'\n'+(launch if '--launch' in sys.argv else diagnose if '--diagnose' in sys.argv else status)
cmd="python3 -c \"import base64;exec(base64.b64decode('"+base64.b64encode(code.encode()).decode()+"'))\""
payload=json.dumps({'key':(Path(__file__).resolve().parents[2]/'.runtime-secrets/taotoken-evolution-20261123.key').read_text().strip()}) if '--launch' in sys.argv else ''
r=subprocess.run(['ssh','-T','-o','BatchMode=yes','-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236',cmd],input=payload,capture_output=True,text=True,timeout=90)
print(r.stdout);print(r.stderr[-1200:]);r.check_returncode()
if '--launch' not in sys.argv and '--diagnose' not in sys.argv:
 out=Path(__file__).resolve().parents[1]/'verification/v8-random5-20261201/status.json'
 out.write_text(json.dumps(json.loads(r.stdout),indent=2),encoding='utf-8')
