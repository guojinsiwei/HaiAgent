"""Check historical model IDs, budget admissions and grade diagnostics. No prompts or test content exported."""
from collect_tb import OUT, PROGRAM
import subprocess, json
script=PROGRAM.split('  inst=')[0]+r'''
  from urllib.parse import urlsplit
  k=live.parent.parent
  c=read(k/'result.json')
  summary={}
  for f in (k/'verifier').glob('*.txt'):
   if 'stdout' in f.name or 'stderr' in f.name:
    text=f.read_text(errors='replace')
    summary[f.name]=[len(text),re.findall(r'\d+ (?:passed|failed|errors?|skipped)',text)[-5:],
      sorted(set(re.findall('(?:ReadTimeout|ConnectTimeout|ConnectionError|Temporary failure|Failed to resolve|Connection refused|no tests ran|ModuleNotFoundError|OutOfMemoryError|No space left on device|Could not resolve host)',text)))]
  provider=set()
  for e in events(live/'provider-events.jsonl'):
   if e.get('event')=='request':
    provider.add((urlsplit(e.get('endpoint') or '').hostname,e.get('requested_model')))
  ready=next(e for e in events(live/'shared.jsonl') if e['event']=='budget_ready')
  ready={k:v for k,v in ready.items() if k in ('requests','tools','seconds','estimatePeakCny')}
  allrows.append(dict(task=task,method=label,summary=summary,provider=sorted(provider),budget=ready,exception=bool(c.get('exception_info'))))
print(json.dumps(allrows))
'''
ssh=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=12','-J','jumpServer','surf3-new','python3 -B -']
data=json.loads(subprocess.run(ssh,input=script.encode(),stdout=subprocess.PIPE,check=True,timeout=110).stdout)
assert len(data)==58
(OUT/'grade_summary.json').write_text(json.dumps(data,indent=1),encoding='utf-8')
from collections import Counter
print(Counter(str(v['budget']) for v in data).most_common(2),Counter(str(v['provider']) for v in data))
print(sum(x['exception'] for x in data))
for x in data:
 if x['task'] in ('chess-best-move','hf-model-inference','mcmc-sampling-stan','install-windows-3.11','pypi-server') or any(v[2] for v in x['summary'].values()):print(x['task'],x['method'],x['summary'])
