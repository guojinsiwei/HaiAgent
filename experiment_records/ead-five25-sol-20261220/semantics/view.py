import sys,json
from pathlib import Path
folder,ids=sys.argv[1:3]
cmd,out=map(int,sys.argv[3:5])
def clip(s,n):
    s=' '.join(str(s).split())
    return s if len(s)<=n else s[:n*2//3]+'~'+s[-(n//3):]
for name in ids.split(','):
    f=Path(__file__).parent/folder/(name+'.json')
    if not f.exists():continue
    print(name)
    for i,step,tool,params,status,result in json.loads(f.read_bytes()):
        if len(sys.argv)>5 and str(i)not in sys.argv[5].split(','):continue
        print(f'{i}({step})',tool,clip(params,cmd),'!'if status!='completed'else '>',clip(result,out) if out else '')

