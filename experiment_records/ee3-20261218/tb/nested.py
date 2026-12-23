"""Read supplemental trial metadata and distinguish missing reservation settings from defaults."""
from verify import ROOT,program
import verify,json
from concurrent.futures import ThreadPoolExecutor
verify.program=program.split('records=[]')[0]+r"""
out=dict(nested=[],config=[],pilot=[])
for d in sorted(B.glob('*tb2*')):
 if not d.is_dir():continue
 if 'pairfill' in d.name:
  out['nested'].append([d.name,[f.name for f in d.iterdir()][:25]])
 for f in (*d.glob('*/admissions.json'),*d.glob('*/*/admissions.json')):
  r=read(f)
  if not isinstance(r,dict):continue
  c=Counter(e.get('arm') for e in r.get('rows',[]) if e.get('state')=='done')
  if c:out['nested'].append([str(f.relative_to(B)),dict(c)])
 if d.name not in ('tb2-delta-recuris-paired36-relaycore-20261206-surf3','tb2-delta-recuris-paired36-relaycore-20261206-surf3-tail-fix2','tb2-gpt62sol-delta-delta2-paired8-20261212','tb2-gpt62sol-paired30-20261211','tb2-delta-v3-12-20261218','tb2-delta-v3-12-20261218-repair5'): continue
 p=read(d/'protocol.json')
 a=read(d/'admissions.json')
 budget={}
 for r in a['rows']:
  if r['state']!='done' or r['arm'] not in ('delta','hld-new','recuris'): continue
  l=list((d/'jobs'/r['job']).glob('*/agent/live'))
  if not l:continue
  z=next((x for x in events(l[0]/'shared.jsonl') if x['event']=='budget_ready'),{})
  y=(r['arm'],r['task'],read(l[0]/'loaded-candidate.json').get('method'),keep(z,['requests','tools','seconds','estimatePeakCny']))
  if 'gpt62' in d.name or 'v3' in d.name: out['pilot'].append([d.name,y])
  if r['task'] in ('mteb-retrieve','regex-chess'):
   budget[r['task']]=dict(info=y,files=[f.name for f in l[0].glob('*.jsonl')],fields=[(k,str(v)[:30]) for k,v in p.items() if any(t in k for t in ('reservation','max_token','output_token'))])
 if 'paired36' in d.name:
  examples=[]
  for code in [*d.glob('*.py'),*d.glob('*/*.py'),*d.glob('*.mjs'),*d.glob('*/*.mjs')]:
   if code.stat().st_size>1500000:continue
   for line in code.read_text(errors='replace').splitlines():
    if re.search(r'provider_billed_output_reservation|reservedOutputTokens|output.reservation|reserveOutput|billed_output|[65]5536|65_536',line,re.I) and not re.search(r'key|credential|password|bearer|sk-',line,re.I):
     examples.append([str(code.relative_to(d)),line.strip()[:180]])
  out['config'].append([d.name,budget,examples[:35]])
print(json.dumps(out))
"""
if __name__=='__main__':
 hosts=['surf3','wz7']
 with ThreadPoolExecutor(max_workers=2) as pool:obs=dict(zip(hosts,pool.map(verify.fetch,hosts)))
 (ROOT/'nested.json').write_text(json.dumps(obs,ensure_ascii=False,indent=1),encoding='utf8')
 print([(k,len(v['nested']),len(v['pilot'])) for k,v in obs.items()])

