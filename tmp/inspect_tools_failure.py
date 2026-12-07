"""Public exception metadata only; do not emit prompt/log bodies or keys."""
import json
from pathlib import Path
ROOT=Path('/var/tmp/longcli-dh-tools-context-repair2-20261008')
for d in sorted((ROOT/'jobs').iterdir()):
    p=d/'health.json'
    if not p.exists():continue
    h=json.loads(p.read_text())
    if h.get('last_event') in ('infrastructure_error','context_budget_failure'):
        print(json.dumps({'job':d.name,'last_event':h.get('last_event'),'fault':h.get('engineering_fault')}))
    t=d/'trace/events.jsonl'
    if not t.exists():continue
    for line in t.open():
        e=json.loads(line)
        if e.get('event') not in ('infrastructure_error','context_budget_failure'):continue
        print(json.dumps({'job':d.name,'event':e.get('event'),
            **{k:e[k] for k in ('error_type','error_frames','frames','traceback','reason') if k in e}},ensure_ascii=False))
