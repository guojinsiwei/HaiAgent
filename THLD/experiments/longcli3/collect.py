from pathlib import Path
import json,time
R=Path(__file__).resolve().parent
old=json.loads((R/'historical-baseline.json').read_text());records=[]
for row in json.loads((R/'protocol.json').read_text())['tasks']:
 t=row['task'];d=R/'jobs'/('thld--'+t);s=json.loads((d/'status.json').read_text()) if (d/'status.json').exists() else {'phase':'queued'}
 p=d/'run/result/requests.jsonl';calls=[json.loads(x) for x in p.read_text().splitlines()] if p.exists() else [];settled=[c for c in calls if c.get('event')=='settled'];b=old[t]['usage'];base=sum(b.get(k,0) for k in ['inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens']);tokens=sum(c.get('tokens',0) for c in settled)
 g=s.get('grade',{});m=s.get('method') or {}
 records.append({'task':t,'phase':s['phase'],'hld_tokens':base,'hld_requests':b['requests'],'hld_success':old[t]['summary'].get('official_success'),'thld_tokens':tokens,'thld_requests':len(settled),'unknown':sum(c['status']=='unknown' for c in settled),'thld_success':g.get('official_success'),'f2p':g.get('f2p'),'method_status':m.get('status'),'error':m.get('error',s.get('error')),'token_reduction':1-tokens/base if s['phase']=='finished' else None})
a={'time':time.time(),'finished':(R/'finished.json').exists(),'records':records,'scope':'Historical exploratory comparison; THLD 2M token cap, HLD 24 CNY cap; new native DSH defaults; not matched causal test'}
(R/'comparison.json').write_text(json.dumps(a,indent=2));print(json.dumps(a,ensure_ascii=False))
