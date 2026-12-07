from pathlib import Path
import json
N=Path('/data/share/lizh639/kam-matched100-20261029');rows=[]
for b in ['osworld','webarena_verified']:
 for d in (N/'environments'/b/'runs/suz').glob('*'):
    if not (d/'result.json').exists():continue
    result=json.loads((d/'result.json').read_text());status=result.get('agent_status','')
    if not any(k in status for k in ['token bound','controller unavailable','critic_recovery_protocol']):continue
    cfg=json.loads((d/'run-config.json').read_text())
    events=[]
    if (d/'cost-ledger.jsonl').exists():
        for line in (d/'cost-ledger.jsonl').read_text().splitlines():
            try:events.append(json.loads(line))
            except ValueError:pass
    settled=[e for e in events if e.get('status')=='settled']
    rows.append(dict(benchmark=b,task=d.name,status=status,score=result['official_score'],steps=result['executed_batches'],caps={k:cfg.get(k) for k in ['max_input_tokens','max_output_tokens','role_max_tokens']},last_call=settled[-1] if settled else None))
(N.parent/'kam-mechanism-audit-20261029-141926/token-bound-audit.json').write_text(json.dumps(rows,indent=2));print(json.dumps(rows))
