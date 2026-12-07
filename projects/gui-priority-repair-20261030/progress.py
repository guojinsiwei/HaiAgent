"""Read-only progress and actual-inference proof for the priority campaign."""
from pathlib import Path
import collections,hashlib,json,time
R=Path(__file__).resolve().parent
def read(p):
    try:return json.loads(p.read_text())
    except (OSError,ValueError):return {}
state=read(R/'queue-state.json');proof={};problems=[]
for j in state.get('jobs',[]):
    if j['stage'] in ('engineering_failure','budget_held'):problems.append(j)
    out=Path(j['output']);events=[]
    if out.exists():
        for f in out.rglob('cost-ledger.jsonl'):
            for line in f.read_text().splitlines():
                try:events.append(json.loads(line))
                except ValueError:pass
    settled=[e for e in events if e.get('status')=='settled']
    if settled:
        proof.setdefault(j['method'],[]).append(dict(benchmark=j['benchmark'],task=j['task'],settled=len(settled),roles=dict(collections.Counter(e.get('role') for e in settled)),output=str(out)))
value=dict(time=time.time(),status=read(R/'status.json'),actual_paid_responses=proof,problems=problems,summary=read(R/'comparison.json').get('summary'))
(R/'live-proof.json').write_text(json.dumps(value,ensure_ascii=False,indent=2))
print(json.dumps(value,ensure_ascii=False,indent=2))
