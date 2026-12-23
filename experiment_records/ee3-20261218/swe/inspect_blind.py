"""Compact blind displays for manual checks, no execution."""
from pathlib import Path
import json,sys,re,collections
root=Path(__file__).resolve().parents[1]/'blind'/'swe'
records={f.stem:json.loads(f.read_bytes()) for f in root.glob('*.json')}
records={k:v for k,v in records.items() if v['hits']}
order=sorted(records,key=lambda k:records[k]['task'])
def norm(s):return re.sub(r'\s+',' ',s).strip()
def shorten(s,n):
 s=norm(s)
 if len(s)<=n:return s
 return s[:int(n*.49)]+'…'+s[-int(n*.49):]
def useful(a):
 c=re.sub(r'^cd /testbed && ','',a['cmd'])
 if re.search(r'^(?:read|edit|write|glob|grep|sed|cat|ls|find|head|tail|awk|wc|echo|git diff|git status|git log|rg|pwd|which|test |nl |env |diff |grep:|cp )',c) and not re.search(r'pytest |python.*[ (]*-[c ]|python.*<<| tox |repro|test.*\.log',c):return False
 return bool(re.search(r'python|pytest|test |\.sh\b|pylint|unittest|bash|invoke |sphinx|tox|.py\b|repro|lint',c))
def brief(a,detail=0):
 c=a['cmd'];o=a['out']
 c=re.sub(r'^(?:cd /testbed && |cd /testbed; )','',c)
 e=re.findall(r'(?im)^.*?(?:(?:\w+Error|Exception):|failed|failures|^E\s+|actual|observed|expected|BUG|wrong|mismatch|issue|reproduced|discrepanc|original|FAIL!|correct|returncode).{0,150}',o)
 sig=';'.join(shorten(x,105) for x in e[-2:])
 if sig and len(o)>160: out=sig+' '+o[-70:]
 else:out=o
 if detail:out=o
 return f"{a['n']}.{a['turn']} {shorten(c,65 if not detail else 160)}>{shorten(out,145 if not detail else detail)}"
if __name__=='__main__':
 for k in sys.argv[1:]:
  if k=='list':
   for i,id in enumerate(order):print(i,id,records[id]['task'],len(records[id]['steps']),len(records[id]['hits']))
   continue
  parts=list(map(int,k.split(':')))
  if len(parts)==2:
   for i in range(*parts):
    id=order[i];r=records[id]
    print('\n',i,id,r['task'])
    intro=next((a['out'] for a in r['steps'] if 'BENCHMARK_INSTRUCTION' in a['cmd'] and len(a['out'])>150),None)
    if intro:print(shorten(re.sub(r'^(?:<path>.*?<content>|.*?## Issue\\n)','',norm(intro)),140))
    for a in r['steps']:
     if useful(a) and (a['n'] in r['hits'] or re.search(r'passed|FAIL|error|wrong|should|bug|correct|False|True|discrepanc|different|fix|expected',a['out'],re.I)):
      if re.search(r'(?:no module named|ModuleNotFoundError|command not found|no tests ran|not a git repo)',a['out'],re.I):continue
      print(brief(a))
  elif len(parts)>=3:
   i,x,y=parts[:3];id=order[i];r=records[id]
   print(i,id,r['task'])
   for a in r['steps'][x-1:y]:print(brief(a,parts[3] if len(parts)>3 else 155))
