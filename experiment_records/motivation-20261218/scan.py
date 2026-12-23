"""Display candidate observations in deidentified historical trajectories, without executing them."""
from pathlib import Path
import re,json,sys
SRC=Path(__file__).resolve().parents[1]/'ee3-20261218'
def raw(f):return json.loads(f.read_bytes())
def subset(prefix):return [p for p in sorted((SRC/'blind/swe').glob('*.json')) if p.stem[0] in prefix]
def text(a):
 c=a['cmd']
 try:
  o=json.loads(c[c.index('{'):])
  if c[:5] in ('write','edit '):return c[:5]+str(o.get('file_path',''))
  return o['command']
 except: return c
def short(s,n=52):
 s=' '.join(str(s).split()).replace('/opt/miniconda3/envs/testbed/bin/','').replace('cd /testbed && ','').replace('/testbed/','')
 return s if len(s)<=n else s[:n//2+4]+'…'+s[-n//2+4:]
def iswrite(x):return re.search(r'^(?:write|edit)\b|write_text\(|write_bytes\(|\.write\(|sed\s+-\w*i|git (?:apply|checkout|restore)|(?:patch|tee)\s+|cp\s+|>\s*[\w./-]+\.py\b|,[ \x27"]*[wa]\+?[\x27"]',text(x))
def ignore(a):return re.match('^(?:read|list|grep|glob|job_list) ',text(a)) or re.match('^(?:Error: invalid justification|Error: sandbox escalation)',a['out'] or '')
def display(a,sz=60):print(a["n"],short(text(a),sz),short(a['out'],sz))
if __name__=='__main__':
 z=subset('89abcdef')
 print(len(z))
 for line in sys.argv[1:]:
  if '-' in line:
   left,right=map(int,line.split('-'))
   for i,p in enumerate(z[left:right],left):
    d=raw(p);print(i,p.stem,d['task'])
    for a in d['steps']:
     if ignore(a):continue
     if iswrite(a) or re.search('python|pytest|/tmp/|unittest|pylint ',text(a)):
      display(a,43)
      if iswrite(a) and re.match('^(edit|write)',text(a)) and not re.search('test[s_/]|/tmp/|reproj|invalid|[Ee]rror:',text(a).replace('/testbed/','')+' '+(a['out'] or '')[:24]):break
  else:
   n,b,e,*w=map(int,line.split(':'));d=raw(z[n]);print(n,d['task'])
   for a in d['steps'][b-1:e]:
    if not ignore(a):display(a,w[0] if w else 150)
