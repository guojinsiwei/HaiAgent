import json, sys, re
from pathlib import Path
H=Path(__file__).resolve().parent
def short(s,k):
    return s if len(s)<=k else s[:int(k*.55)]+'…'+s[-int(k*.45):]
def show(pattern,k=75,mode='full'):
 for f in sorted((H/'blind').glob(pattern+'*.json')):
    r=json.loads(f.read_bytes());win=r['windows']
    print('\n',f.stem,r['task'],len(r['steps']),win)
    print(' | '.join(json.loads((H/('tb2' if f.stem[0]=='T' else 'longcli')/'rubric.json').read_bytes())[r['task']]))
    seen={}
    for n,c,o,e in r['steps']:
        active=any(a<=n<=b for a,b in win)
        item=c+'::'+o
        if mode=='focus' and not active and not any(b<n<=b+12 for a,b in win):
            if not re.search(r'test|check|grade|pytest|python|make |cmake|[.]ok |ok -|run |[./]grad[e]| -q |PASS|FAILED|assert|error:',c+' '+o[-190:],re.I):continue
            if item in seen:continue
        if mode.isdigit() and n!=int(mode):continue
        if '-' in mode:
            a,b=map(int,mode.split('-'))
            if not a<=n<=b:continue
        if not mode.isdigit() and item in seen: print(n,'=',seen[item]);continue
        seen[item]=n
        print(('*' if active else '')+str(n),short(c,k),'=>',e if e!=None else '',short(o,k))
if __name__=='__main__':
 sys.stdout.reconfigure(encoding='utf8')
 for pattern in sys.argv[1].split(','):show(pattern,int(sys.argv[2]) if len(sys.argv)>2 else 75,sys.argv[3] if len(sys.argv)>3 else 'full')
