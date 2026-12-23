"""Deterministic, outcome-independent masking and window selection."""
import json, hashlib, re, sys
from pathlib import Path
H=Path(__file__).resolve().parent
def mask(s):
    s=re.sub(r'(?i)\b(kz[-_]|dsh[-_]|recuris|delta2?|hld|taco[-_]|lats[-_])[\w-]*','agent',str(s or ''))
    s=re.sub(r'\s+',' ',s).strip()
    return s
def windows(n):
    blocks=[(k,min(n,k+11)) for k in range(1,n+1,12)]
    if not blocks:return []
    return [blocks[i] for i in sorted({0,(len(blocks)-1)//2,len(blocks)-1})]
def anonymize(d):
    target=H/'blind'
    target.mkdir(exist_ok=True)
    roster=sorted(json.loads((H/('longcli' if d=='extra' else d)/'tasks.json').read_bytes()))
    mapping={}
    for row in map(json.loads,(H/d/'traces.jsonl').read_bytes().splitlines()):
        task=row['task']
        code=hashlib.sha256(('protocol-1:blind:af602:'+d+task+row['method']).encode()).hexdigest()[:6]
        key={'longcli':'L','tb2':'T','extra':'X'}[d]+('%02d'%roster.index(task))+'-'+code
        assert key not in mapping
        steps=[]
        for i,s in enumerate(row['steps'],1):
            assert s['n']==i
            if d in ('tb2','extra') and re.match(r'^Error: (invalid justification|sandbox escalation)',s.get('out') or '',re.I):
                continue
            step=[len(steps)+1,mask(s['cmd']),mask(s['out']),s.get('exit')]
            steps.append(step)
        r=dict(id=key,task=task,windows=windows(len(steps)),steps=steps)
        (target/(key+'.json')).write_text(json.dumps(r,ensure_ascii=False),encoding='utf8')
        mapping[key]={'task':task,'method':row['method'],'n':len(steps)}
    (H/d/'mapping.json').write_text(json.dumps(mapping,indent=2,sort_keys=True),encoding='utf8')
    print(d,len(mapping),sum(len(windows(r['n'])) for r in mapping.values()))
if __name__=='__main__':
    for d in sys.argv[1:]:anonymize(d)
