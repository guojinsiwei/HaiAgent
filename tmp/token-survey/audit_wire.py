from pathlib import Path
import json,re,collections
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent
paths=[ROOT/s for s in (OUT/'all_candidates.txt').read_text(encoding='utf-8-sig').splitlines()]
selected=[p for p in paths if p.name=='model-audit.jsonl' and p.parts[len(ROOT.parts)]=='experiment_records']
selected += [p for p in paths if p.suffix=='.jsonl' and any(x in str(p) for x in ['nbody-events','duckdb-events','langchain-events','scheme-events-snapshot','matpower-events-final','unison-events-final'])]
out=[]
for i,p in enumerate(selected):
    totals=collections.Counter();seen=set();mods=set();times=[];header={};errors=0;ended=False
    for raw in p.open('rb'):
        if not any(w in raw for w in [b'"wire_response"',b'"api_end"',b'"header"',b'"run_end"']):continue
        try:x=json.loads(raw)
        except Exception:errors+=1;continue
        event=x.get('event')
        if event=='header':header={k:x[k] for k in ['task_id','run_id','method','time'] if k in x};continue
        if event=='run_end':ended=True;continue
        if event not in ['wire_response','api_end']:continue
        env=x.get('envelope') or x;u=env.get('usage') or {}
        if not u:continue
        rid=env.get('id') or x.get('sha256') or str(x.get('sequence'))
        if rid in seen:continue
        seen.add(rid)
        for k in ['prompt_tokens','completion_tokens','total_tokens']:totals[k]+=int(u.get(k,0))
        totals['cached_prompt_tokens']+=int(u.get('prompt_cache_hit_tokens',u.get('prompt_tokens_details',{}).get('cached_tokens',0)))
        totals['cache_miss_prompt_tokens']+=int(u.get('prompt_cache_miss_tokens',0))
        model=env.get('model') or x.get('returned_model')
        if model:mods.add(model)
        if env.get('created') or x.get('time'):times.append(env.get('created') or x['time'])
    if totals:
        task=header.get('task_id') or p.parent.name.split('--')[-1]
        out.append(dict(source=str(p.relative_to(ROOT)),task=task,header=header,usage=dict(totals),responses=len(seen),models=sorted(mods),first=min(times) if times else None,last=max(times) if times else None,ended=ended,parse_errors=errors))
    if i%20==0:print('processed',i+1,'/',len(selected),flush=True)
(OUT/'wire_totals.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
rows=json.loads((OUT/'official_candidates.json').read_text(encoding='utf8'));keys={(r['task'],r['usage']['prompt_tokens'],r['usage']['completion_tokens']) for r in rows}
new=[]
for r in out:
    k=(r['task'],r['usage']['prompt_tokens'],r['usage']['completion_tokens'])
    if k not in keys:new.append(r)
print('WIRE_LOGS',len(out),'NEW_OR_MISMATCH',len(new))
for r in new:print(r['source'],r['task'],r['usage']['total_tokens'],r['responses'],r['header'])
