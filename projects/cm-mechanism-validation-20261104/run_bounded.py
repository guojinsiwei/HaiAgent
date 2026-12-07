"""Explicitly authorized, finite eight-arm study; never resumes formal queues."""
from pathlib import Path
import argparse,json,subprocess,sys
p=argparse.ArgumentParser();p.add_argument('--authorization',required=True);a=p.parse_args()
root=Path(__file__).resolve().parent;auth=json.loads(Path(a.authorization).read_bytes())
assert auth['status']=='approved' and auth['budget_cny']==3 and auth['max_model_requests']==16
assert not (root/'USER-STOP.json').exists()
progress=root/'live-progress.json';assert not progress.exists(),'manual review required before any resume'
node='/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/.venv/bin/node'
registry='/data/share/lizh639/cm-live-validation-20261103/registry-r5'
# Freeze case/repetition order before observing any new output.
schedule=[('normal-9',0,'baseline'),('normal-9',0,'candidate'),
          ('citation-failure-116',0,'candidate'),('citation-failure-116',0,'baseline'),
          ('citation-failure-116',1,'baseline'),('citation-failure-116',1,'candidate'),
          ('citation-failure-116',2,'candidate'),('citation-failure-116',2,'baseline')]
results=[]
for case,repeat,arm in schedule:
    if (root/'USER-STOP.json').exists():break
    out=root/'live'/case/str(repeat)/arm
    cmd=[sys.executable,'-B',str(root/'solver_arm.py'),'--runtime',str(root/'runtime'),
        '--fixture',str(root/'captures/694/fixtures'/case),'--registry',registry,'--node',node,
        '--preflight',str(root/'preflight-r3'/case),'--output',str(out),'--arm',arm,
        '--mode','live','--authorization',a.authorization]
    progress.write_text(json.dumps({'status':'running','current':{'case':case,'repeat':repeat,'arm':arm},'completed':results},indent=2))
    process=subprocess.run(cmd,capture_output=True,text=True,timeout=2100)
    out.mkdir(parents=True,exist_ok=True)
    (out/'worker.stdout.log').write_text(process.stdout);(out/'worker.stderr.log').write_text(process.stderr)
    result=json.loads((out/'result.json').read_bytes()) if (out/'result.json').exists() else {'status':'missing_result','ledger_closed':False}
    results.append({'case':case,'repeat':repeat,'arm':arm,'output':str(out),'result':result})
    if process.returncode or not result.get('ledger_closed') or result['status'] in ['engineering_error','transport_or_budget_stop','missing_result']:
        break
progress.write_text(json.dumps({'status':'finished' if len(results)==8 else 'stopped_early','completed':results},indent=2))
print(json.dumps({'arms_completed':len(results),'status':'finished' if len(results)==8 else 'stopped_early'}))
