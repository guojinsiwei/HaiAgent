import json, random, pathlib
H=pathlib.Path(__file__).parent
s=json.loads((H/'snapshot.json').read_text(encoding='utf-8-sig'))
rng=random.Random(3508251)
d=H/'views'
d.mkdir(exist_ok=True)
key={}
for i in range(1,26):
    a,b=sorted([r for r in s['rows'] if r['n']==i],key=lambda r:r['arm'])
    assert a['task']==b['task'] and not(a['issues'] or b['issues']) and a['arm']!=b['arm']
    steps=min(len(a['steps']),len(b['steps']))
    for side,row in zip("XY",rng.sample([a,b],2)):
        code=f'{i:02}{side}'
        key[code]=row['trial']
        acts=[z for t in row['steps'][:steps] for z in t['actions']]
        lines=[code+' '+row['task'][:55]+' calls='+str(len(acts))]
        full=['{}'.format(lines[0])]
        for z in acts:
            prefix=str(z['id'])+' '+z['name']+' '+z['status']
            try:
                arg=json.loads(z['code']); arg=" ".join(str(y) for k,y in arg.items() if k!='description')
            except ValueError:arg=z['code']
            arg=' '.join(arg.split())
            out=' '.join(str(z['out']).split())
            lines.append(f"{prefix} {arg[:130]} -> {out[:120]}")
            full.append(f"{prefix} {arg} -> {out}")
        (d/(code+'.txt')).write_text('\n'.join(lines)+'\n',encoding='utf-8')
        (d/(code+'.full')).write_text('\n'.join(full)+'\n',encoding='utf-8')
(H/'keys.json').write_text(json.dumps(key),encoding='utf-8')
