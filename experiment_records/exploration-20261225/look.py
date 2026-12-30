import sys,re,json
from pathlib import Path
d=Path('blind')/sys.argv[1]
def squash(t,n):
 t=' '.join(t.split())
 return t if len(t)<=n else t[:n//2]+'...'+t[-n//2:]
for f in sorted(d.glob('*.txt')):
 if (len(sys.argv)>2 and f.stem not in sys.argv[2:]) or (len(sys.argv)==2 and f.stem=='seed') or f.name=='probes.txt':continue
 print(f.stem)
 for i,command,o in re.findall(r'(?ms)^(\d+) bash (\{[^\n]*\})\n=>(.*?)(?=^\d+ \w+ \{|\Z)',f.read_text(encoding='utf8')):
  c=json.loads(command)['command']
  if not re.search(r'(?:^|[\s;&|/])(python[.0-9]*|py\.?test|tox|pylint|bash|make|sh)(?:\s|$)',c):continue
  print(i,squash(c,110),'=>',squash(o,140))
