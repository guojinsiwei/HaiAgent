from pathlib import Path
import collections,hashlib,json,re
R=Path(__file__).resolve().parent
data=json.loads((R/'deep-new.json').read_text(encoding='utf-8'))
old=json.loads((R/'deep-hld.json').read_text(encoding='utf-8'))
def phase(tool,a):
 c=a.get('command','') if isinstance(a,dict) else str(a)
 if tool in ['write','edit'] or re.search(r'write_text|write_bytes|\.write\(|cat\s*>|sed\s+-i',c):return 'implementation'
 if re.search(r'pytest|eval\.py|test_\w+\.py|test\.sh|dev_check|assert |check_output',c):return 'validation'
 if re.search(r'perf_counter|timeit|benchmark|np\.median',c):return 'measurement'
 if re.search(r'pip install|apt-get|which |import .*version|nvidia-smi',c):return 'dependency'
 return 'inspection'
rows=[]
for tr in data['trajectories']:
 steps=tr['steps'];task=tr['source'].split('/jobs/thld-')[1].split('/')[0];runs=[];signatures=collections.Counter()
 for n,s in enumerate(steps,1):
  a=s['args'];kind=phase(s['tool'],a);s['audit']={'index':n,'phase':kind,'textSha256':hashlib.sha256(s['text'].encode()).hexdigest()}
  c=a.get('command',json.dumps(a)) if isinstance(a,dict) else str(a)
  key=re.sub(r'\b\d+(?:\.\d+)?\b','#',c);key=re.sub(r'\s+',' ',key).strip();signatures[key]+=1
  if runs and runs[-1]['phase']==kind:runs[-1]['end']=n
  else:runs.append(dict(start=n,end=n,phase=kind))
 h=next(t for t in old if t['task']==task);hc=[e for e in h['events'] if e.get('type')=='tool_call']
 rows.append(dict(session=tr['session_id'],task=task,steps=len(steps),phases=dict(collections.Counter(s['audit']['phase'] for s in steps)),
  runs=runs,canonicalUnique=len(signatures),largestClusters=[{'count':v,'command':k[:450]} for k,v in signatures.most_common(3)],
  hldToolCounts=dict(collections.Counter(e.get('tool') for e in hc)),hldSteps=len(hc),
  milestones=[dict(step=s['audit']['index'],phase=s['audit']['phase'],tool=s['tool'],args=s['args'],output=s['text']) for s in steps if s['audit']['phase'] in ['implementation','validation']],
  source=tr['source'],sessionSha256=tr['session_sha256']))
(R/'step-annotations.json').write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
(R/'paired-phases.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps([dict(task=r['task'],steps=r['steps'],phases=r['phases'],hld=r['hldToolCounts'],phaseRuns=len(r['runs'])) for r in rows],ensure_ascii=False))
