"""Read-only follow-up: exact attribution and data contract checks."""
import json, sys, importlib.util, hashlib
from pathlib import Path
from collections import Counter

def read(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]

for root in [Path('/var/tmp/lizh639-lhtb-hai082-only-r1'),Path('/var/tmp/lizh639-lhtb-bestfgs-v181-only-r1')]:
    spec=importlib.util.spec_from_file_location('outcome',root/'outcomes.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    for item in json.loads((root/'summary.json').read_text()):
        agent=Path(item['report']).parent/'agent'
        ev=read(agent/'method/events.jsonl');au=read(agent/'audit.jsonl')
        out={'method':item['method'],'task':item['task']}
        if item['method']=='hai':
            rc=[e for e in ev if e['event']=='request_context']
            mem=[e for e in ev if e['event']=='automatic_memory']
            out.update(memory_events=len(mem),distinct_memory_ids=len({e['memory_id'] for e in mem}),
                requests_with_stored_memory=sum(e['memory_count']>0 for e in rc),
                requests_with_visible_memory=sum(bool(e['selected_memory_ids']) for e in rc),
                max_stored_memory=max([e['memory_count'] for e in rc] or [0]))
            uses=[e['usage'] for e in ev if e['event']=='api_end' and e.get('usage')]
            out['usage']={k:sum(u.get(k,0) for u in uses) for k in ('prompt_tokens','completion_tokens','prompt_cache_hit_tokens')}
            out['api_end_status']=dict(Counter(e.get('status') for e in ev if e['event']=='api_end'))
            out['api_failures']=[e for e in ev if e['event']=='api_end' and e.get('status')!='response']
            if item['task'] in ('foldseek-paper-reproduction','satellite-flood-change-detection-audit','epa-swmm-stormwater-regression-audit'):
                out['original_classification']=module.classify(item,au)
                out['classification_without_utilization_event']=module.classify(item,[e for e in au if e['event']!='mechanism_utilization'])
            if item['task']=='foldseek-paper-reproduction':
                out['method_files']=[p.name for p in (agent/'method').iterdir() if p.is_file()]
                rq=next(e for e in au if e['event']=='model_request' and len(json.dumps(e['messages']))>15000)
                panel=json.loads(rq['messages'][1]['content'])
                out['panel_keys']=list(panel)
                out['context_keys']=list(panel.get('context',{}))
                out['header_protocol']=ev[0].get('protocol')
        else:
            requests=[e for e in ev if e['event']=='model_request']
            out['max_recent_decisions']=max(len(e['payload'].get('recent_decisions',[])) for e in requests)
            out['max_visible_evidence']=max(len(e['payload']['fixed_context'].get('evidence',[])) for e in requests)
            header=ev[0]
            out['wire_source_matches']=hashlib.sha256((root/'bestfgs-project/src/bestfgs/retrac_adapter.py').read_bytes()).hexdigest()==header['source_hashes']['retrac_adapter.py']
            for i,e in enumerate(ev):
                if e['event']=='advisor_deferred':
                    request=next(r for r in reversed(ev[:i]) if r['event']=='model_request' and r['role']=='advisor')
                    response=next(r for r in reversed(ev[:i]) if r['event']=='model_response' and r['role']=='advisor')
                    out['advisor_evidence_check']={'visible':[r['id'] for r in request['payload']['fixed_context']['evidence']], 'response':response['response']}
            memories=[]
            for i,e in enumerate(ev):
                if e['event']=='memory_rejected':
                    response=next(r for r in reversed(ev[:i]) if r['event']=='model_response' and r['role']=='action')
                    request=next(r for r in reversed(ev[:i]) if r['event']=='model_request' and r['role']=='action')
                    memories.append({'memory':response['response'].get('memory'), 'visible':[r['id'] for r in request['payload']['fixed_context']['evidence']]})
            if memories:out['memory_evidence_checks']=memories
        print(json.dumps(out,ensure_ascii=False))
