"""Remove benchmark credential fixtures from local audit copies without changing action IDs."""
from pathlib import Path
import gzip,json,re
ROOT=Path(__file__).resolve().parent
rules=[
 (r'(?:AKIA|ASIA)[A-Z0-9]{16}', '[aws-fixture]'),
 (r'gh[pousr]_[A-Za-z0-9]{20,}', '[github-fixture]'),
 (r'github_pat_[A-Za-z0-9_]{20,}', '[github-fixture]'),
 (r'hf_[A-Za-z0-9]{20,}', '[hf-fixture]'),
 (r'\$[156]\$[.\w/]{1,32}\$[a-zA-Z0-9./]{20,}', '[fixture-hash]'),
 (r'(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{40}(?![A-Za-z0-9+/])','[fixture-value]'),
]
def clean(s,task):
 for regex,sub in rules:
  if sub=='[fixture-value]' and task!='sanitize-git-repo':continue
  s=re.sub(regex,sub,s)
 return s
def scrub(r):
 task=r['task']
 for step in r['steps']:
  for k in ('cmd','out'):step[k]=clean(step[k],task)
 if 'instruction' in r:r['instruction']=clean(r['instruction'],task)
 return r
def update(p,raw):
 t=p.with_suffix('.tmp')
 t.write_bytes(raw)
 t.replace(p)
if __name__=='__main__':
 for fn in ['surf3','wz7']:
  p=ROOT/(fn+'.json.gz')
  obj=json.loads(gzip.decompress(p.read_bytes()))
  obj['rows']=[scrub(r) for r in obj['rows']]
  update(p,gzip.compress(json.dumps(obj,ensure_ascii=False).encode('utf-8'),compresslevel=3))
 for fn in ['pairs','mismatched']:
  p=ROOT/(fn+'.jsonl')
  rows=[json.loads(l) for l in p.read_text(encoding='utf-8').splitlines()]
  update(p,''.join(json.dumps(scrub(r),ensure_ascii=False,separators=(',',':'),sort_keys=True)+'\n' for r in rows).encode('utf8'))
 for p in (ROOT.parent/'blind'/'tb').glob('*.json'):
  r=json.loads(p.read_bytes())
  before=json.dumps(r)
  scrub(r)
  if before!=json.dumps(r):update(p,json.dumps(r,ensure_ascii=False,indent=1).encode('utf8'))

