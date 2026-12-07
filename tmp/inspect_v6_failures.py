"""Read only compact failure evidence from the sealed cloud experiment."""
import json
from pathlib import Path

ROOT = Path('/var/tmp/lizh639-lhtb-v6-v7-paired8-20260930')
for trial in sorted((ROOT / 'runs').glob('v6-*')):
    outer = list(trial.glob('*/agent/audit.jsonl'))
    if not outer:
        continue
    rows = [json.loads(line) for line in outer[0].read_text().splitlines()]
    end = next((r for r in reversed(rows) if r['event'] == 'method_end'), {})
    result = end.get('result', {})
    if result.get('stop_reason') != 'infrastructure_error':
        continue
    response = next((r.get('response') for r in reversed(rows)
                     if r['event'] == 'model_response' and r.get('role') == 'action'), None)
    inner = list(trial.glob('*/agent/**/events.jsonl'))
    tail = []
    if inner:
        items = [json.loads(line) for line in inner[0].read_text().splitlines()]
        tail = [dict(event=r['event'], command=r.get('command'),
                     error_type=r.get('error_type')) for r in items[-8:]
                if r['event'] not in ('method_end', 'model_request', 'model_response', 'memory_retrieval')]
    print(json.dumps(dict(job=trial.name, error=result.get('error_type'),
                         last_response=response, inner_tail=tail), ensure_ascii=False))
