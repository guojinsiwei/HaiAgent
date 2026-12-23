"""Inspect local archived observations. No commands in the trajectories are run."""
from pathlib import Path
import re,json,csv,sys
from collections import Counter,defaultdict
ROOT=Path(__file__).resolve().parent
SRC=ROOT.parent/'ee3-20261218'
def load(p):return json.loads(p.read_bytes())
def readcsv(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def save(name,rows):
    with (ROOT/name).open('w', encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def reject(a):return re.match('^Error: (?:invalid justification|sandbox escalation)',a['out'] or '',re.I)
def short(s,n):
    s=' '.join(str(s).split()).replace('/opt/miniconda3/envs/testbed/bin/','[env]/').replace('cd /testbed && ','')
    return s if len(s)<=n else s[:n//2+4]+'…'+s[-n//2+4:]
def output(a):return (a.get('out') or '').strip()
def cmd(a):return a['cmd'].strip()
def data():
    for tag in ['pilot','swe','tb']:
        for p in sorted((SRC/'blind'/tag).glob('*.json')):
            d=load(p)
            yield p.stem,tag,d['task'],[x for x in d['steps'] if not reject(x)]
def show(s):
    i,b,e,*w=s.split(':')
    f=next((SRC/'blind').glob('*/'+i+'*.json'))
    tr=load(f);print(f.stem,tr['task'])
    for a in tr['steps'][int(b)-1:int(e)]:
        if reject(a):continue
        n=int(w[0]) if w else 100
        print(str(a['n'])+'/'+str(a['turn']),short(cmd(a),n),short(output(a),int(w[1]) if len(w)>1 else n))
def sign(a):
    o=output(a)
    if re.match(r'^(read|grep|glob|list|write|edit|read_image)\s*\{',cmd(a)):
        return ''
    error=re.findall(r'(?im)^\s*(?:ModuleNotFoundError|ImportError|FileNotFoundError|AttributeError|TypeError|AssertionError|ValueError|KeyError|NameError|IndexError|RuntimeError|SyntaxError|PermissionError|OSError|NotImplementedError|E\s+assert|FAILED\s|FATAL:|Error:|ERROR:|FAIL:|fatal:|[^\n]{1,70}?: (?:command not found|not found|No such file or directory|No module named|cannot access|Permission denied))[^\n]*',o)
    return error[-1].strip()[:200] if error else ''
def find(steps):
    seen=defaultdict(dict)
    for z,a in enumerate(steps):
        c,o=cmd(a),output(a)
        for key,val in [('exact',(c,o) if c and o and o!='(no output)' else ''),('err',sign(a))]:
            if not val:continue
            if val in seen[key]:
                k=seen[key][val]
                b=steps[k]
                if a['turn'] is not None and b['turn'] is not None and a['turn']>b['turn']:
                    yield key,k,z
            seen[key][val]=z
def obs(a):
    # Ignore only pytest timing noise in the displayed test summary.
    return re.sub(r'(?<= in )\d+(?:\.\d+)?s\b','<time>',output(a)),a['exit']
def cycles(d, same=True, minimum=3):
    seq=[(cmd(a),obs(a) if same else None) for a in d]
    picks=[]
    for start in range(len(d)):
        for width in range(1,(len(d)-start)//minimum+1):
            if seq[start]!=seq[start+width]:continue
            j=start+width
            while (j+width<=len(d) and seq[start:start+width]==seq[j:j+width]
                    and all(d[k]['turn']>d[k-width]['turn'] for k in range(j,j+width))):
                j+=width
            if j-start>=width*minimum:
                picks.append((start,j,width))
    covered=set()
    for b,e,w in sorted(picks,key=lambda p:(p[0]-p[1],p[2],p[0])):
        if covered.intersection(range(b,e)):continue
        covered.update(range(b,e))
        yield b,e,w
if __name__=='__main__':
    for s in sys.argv[1:]:show(s)
