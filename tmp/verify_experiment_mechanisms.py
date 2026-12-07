"""Read-only inspection of frozen experiment logs. Run on the experiment host."""
import json
import hashlib
import sys
from collections import Counter
from pathlib import Path

ROOTS = [Path('/var/tmp/lizh639-lhtb-hai082-only-r1'), Path('/var/tmp/lizh639-lhtb-bestfgs-v181-only-r1')]
sys.path.insert(0, str(ROOTS[1]/'bestfgs-project/src'))
from bestfgs.prompt_views import classify

def rows(path):
    if not path.exists():
        return
    with path.open() as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)

def short(value, n=350):
    return str(value)[:n]

for root in ROOTS:
    for item in json.loads((root/'summary.json').read_text()):
        trial = Path(item['report']).parent
        agent = trial/'agent'
        events = list(rows(agent/'method/events.jsonl'))
        audit = list(rows(agent/'audit.jsonl'))
        counts = Counter(e.get('event') for e in events)
        tools = [e for e in events if e.get('event')=='tool_call']
        errors = [{k:e.get(k) for k in ('event','role','error_code','failure_kind','error_type','reason')} for e in events+audit if e.get('event') in ('model_error','infrastructure_error','adapter_error','memory_rejected','error')]
        header = next((e for e in events if e.get('event')=='header'), {})
        out = {'root':root.name, 'task':item['task'], 'method_event_types':counts,
               'audit_event_types':Counter(e.get('event') for e in audit),
               'config':header.get('config'), 'errors':errors[:15],
               'tool_heads':Counter((e.get('command',{}).get('argv') or ['?'])[0] for e in tools),
               'max_diagnostic_streak':max([e.get('diagnostic_streak',0) for e in tools] or [0]),
               'max_repeated_failure_streak':max([e.get('repeated_failure_streak',0) for e in tools] or [0]),
               'no_workspace_change':sum(e.get('before')==e.get('after') for e in tools),
               'triggers':[e for e in events if e.get('event') in ('advisor_trigger','advisor_skipped','advisor_deferred','memory_rejected')],
               'audit_tail':[{k:e.get(k) for k in ('event','error_type','stop_reason','error_code','failure_kind')} for e in audit[-5:]]}
        out['tool_samples']=[{k:e.get(k) for k in ('command','before','after','diagnostic_streak','repeated_failure_streak')} for e in tools[:2]]
        out['event_schema']={name:list(next(e for e in events if e.get('event')==name)) for name in list(counts)[:12]}
        out['audit_schema']={name:list(next(e for e in audit if e.get('event')==name)) for name in set(e.get('event') for e in audit)}
        if item['task']=='satellite-flood-change-detection-audit':
            p=trial/'verifier/scorecard.json'
            if p.exists(): out['scorecard']=json.loads(p.read_text())
        for key in ('event_schema','audit_schema','tool_samples','audit_tail','config','errors'):
            out.pop(key, None)
        out['categories']=Counter(classify(e['command']['argv']) for e in tools)
        out['failed_or_blocked']=Counter(str(e['result'].get('return_code')) for e in tools)
        out['tool_result_examples']=[e['result'] for e in tools[:1]]
        out['error_kinds']=Counter(e.get('error_code') for e in events if e.get('event')=='model_error')
        out['failures']=[e for e in events if e.get('event')=='failure']
        out['top_commands']=[(short(cmd,180),n) for cmd,n in Counter(json.dumps(e.get('command',{}).get('argv')) for e in tools).most_common(3)]
        out['memory_rejections']=[e.get('reason') for e in events if e.get('event')=='memory_rejected']
        out['source_matches']={name:hashlib.sha256((ROOTS[1]/'bestfgs-project/src/bestfgs'/name).read_bytes()).hexdigest()==sha for name,sha in header.get('source_hashes',{}).items() if name in ('lean_runtime.py','lean_protocol.py','prompt_views.py','lean_memory.py')}
        if item['method']=='hai':
            out['tool_result_examples']=[]
            ends=[e for e in events if e.get('event')=='api_end']
            out['usage_schema']=ends[0].get('usage') if ends else None
            out['api_errors']=[e for e in ends if e.get('status')!='ok'][:2]
            out['memory_examples']=[{k:e.get(k) for k in ('kind','conclusion','validity')} for e in events if e.get('event')=='automatic_memory'][-2:]
            out['intervention_examples']=[e for e in events if e.get('event')=='memory_intervention'][:1]
        else:
            out['tool_result_examples']=[{k:short(v,180) for k,v in e['result'].items()} for e in tools[:1]]
        print(json.dumps(out, ensure_ascii=False))
