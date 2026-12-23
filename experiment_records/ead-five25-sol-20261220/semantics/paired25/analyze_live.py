"""Audit matched early execution with the same prior ten-round window, and compare equal tool counts."""
from pathlib import Path
import json,csv,collections
H=Path(__file__).parent
def read(n):return json.loads((H/n).read_bytes())
def csvout(n,rows):
    with (H/n).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def measure(z):
    return dict(actions=len(z),distinct=len({e['key'] for e in z if e['label'][0]!='B'}),
       directions=len({e['label'][1] for e in z if e['label'][0]in 'PD'}),
       tested=len({e['label'][1] for e in z if e['label'][0]=='D'}),
       any_test=int(any(e['label'][0]=='D' for e in z)),
       multiple=int(len({e['label'][1] for e in z if e['label'][0]in 'PD'})>=2),
       tests=sum(e['label'][0]=='D' for e in z), repeat=sum(e['label'][0]=='R' for e in z),
       blocked=sum(e['label'][0]=='B' for e in z),failure=sum(e['label'][0]=='F' for e in z),
       unsure=sum(e['label'][0]=='U'for e in z))
def contrasts(rows):
    data={}
    for m in list(rows[0])[4:]:
        z=[[r[m]for r in rows if r['arm']==a] for a in ('delta_v4','ead')]
        diff=[x-y for x,y in zip(*z)]
        data[m]=dict(delta=sum(z[0]),ead=sum(z[1]),higher=sum(t>0 for t in diff),tied=diff.count(0),lower=sum(t<0 for t in diff))
    return data
def run():
    data=read('snapshot.json');by={v['trial']:v for v in data['rows']};keys=read('keys.json')
    assert len(by)==50 and len(keys)==50
    labels={}
    for f in ('app','code','long'):
        a=read(f+'.json');assert not labels.keys()&a.keys();labels.update(a)
    assert len(labels)==25
    actions=[];per=[];versions=collections.Counter()
    for i,d in sorted(labels.items()):
        pair={k:by[keys[i+k]] for k in 'XY'}
        n=min(len(v['steps']) for v in pair.values())
        assert len({r['task']for r in pair.values()})==1 and len({r['arm'] for r in pair.values()})==2
        items={}
        for k,v in pair.items():
            assert not v['issues'] and int(i)==v['n']
            z=[];seq=d[k].split()
            for step in v['steps'][:n]:
                versions[(v['arm'],step['requested'],step['returned'],step['version'],step['snapshot'],step['fingerprint'])]+=1
                for e in step['actions']:
                    h=len(z)+1;tag=seq[h-1];a,b=tag
                    assert h==e['id'] and (a in 'PD' and b in d['routes'] or a in 'OBFIVRU' and b=='0')
                    note=d['notes'][k].get(str(h),'')
                    if a=='D':assert note
                    z.append(dict(task=v['task'],code=i+k,arm=v['arm'],step=e['step'],position=h,tool=e['name'],
                        label=tag,direction=d['routes'].get(b,''),basis=note,trial=v['trial'],uid=step['uid'],event=e['event'],key=e['key'],receipt=e['receipt']))
            assert len(z)==len(seq)
            items[v['arm']]=z
            actions.extend(z)
        for mode,excluded in [('rounds',''),('matched','B'),('productive','BF'),('all_actions','')]:
            v={a:[e for e in w if e['label'][0]not in excluded]for a,w in items.items()}
            cut=n if mode=='rounds' else min(10,*map(len,v.values()))
            for a,w in v.items():
                per.append(dict(window=mode,task=pair['X']['task'],arm=a,cut=cut,**measure(w if mode=='rounds' else w[:cut])))
    stats={}
    for mode in ['rounds','matched','productive','all_actions']:
        r=[x for x in per if x['window']==mode]
        stats[mode]=contrasts(r)
        print(mode,sum(x['cut']for x in r)//2,' '.join(f'{k}={v["delta"]}/{v["ead"]}'for k,v in stats[mode].items()))
    print('rounds',stats['rounds']['directions'],stats['rounds']['tested'])
    print('matched',stats['matched']['directions'],stats['matched']['tested'])
    csvout('live_labels.csv',actions);csvout('live_pairs.csv',per)
    (H/'live_summary.json').write_text(json.dumps(dict(asof=data['at'],stats=stats,models=list(versions.items())),indent=2))
if __name__=='__main__':run()
