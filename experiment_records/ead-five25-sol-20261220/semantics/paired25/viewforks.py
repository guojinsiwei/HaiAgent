import json,random,collections
from pathlib import Path
base=Path(__file__).parent
rows=json.loads((base/'forks.json').read_bytes())['rows']
tasklist=sorted(set(v['task'] for v in rows))
out=base/'proposals'
out.mkdir(exist_ok=True)
mapping={}
rng=random.Random(241971)
for i,task in enumerate(tasklist,1):
    for step in [0,5]:
        z=[v for v in rows if v['task']==task and v['index']==step]
        if not z:continue
        rng.shuffle(z)
        code=f'{i:02}_{step}'
        mapping[code]=[v['blind'] for v in z]
        l=[code+' '+task]
        for j,v in enumerate(z,1):
            cmd=' '.join(v['command'].split())
            l.append(f"{j:02} "+(cmd or '[INVALID]'))
        (out/(code+'.txt')).write_text('\n'.join(l)+'\n',encoding='utf-8')
    print(i,task,len(z))
(base/'map.json').write_text(json.dumps(mapping))
for step in (0,5):
    z=[r for r in rows if r['index']==step]
    print(step,len(z),collections.Counter((r['arm'],r['T'],bool(r['command']))for r in z))
    print(collections.Counter((r['native'],r['accepted'])for r in z if r['arm']=='delta'))
