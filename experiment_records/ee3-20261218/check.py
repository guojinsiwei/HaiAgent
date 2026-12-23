"""Cross-check released tables and compute further descriptive checks off line."""
from score import *
import statistics
def data(name):
    with (ROOT/(name+'.csv')).open(encoding='utf-8-sig') as fh:return list(csv.DictReader(fh))
def main():
    rows=data('trials');rr={r['id']:r for r in rows}
    pairs=data('pairs');ex=[r for r in pairs if r['baseline']=='recuris']
    core=[r for r in ex if r['jointly_blocked']=='1']
    s=read(ROOT/'results.json')['external']
    assert len(rows)==len(rr)==516 and len(pairs)==281
    assert len(ex)==190 and len(set(map(per_task,ex)))==111 and len(core)==50
    grouped=defaultdict(dict)
    for x in ex:
        g=grouped[per_task(x)]
        assert x['model'] not in g
        g[x['model']]=x
    by_task=[]
    for (bench,task),g in sorted(grouped.items()):
        row=dict(benchmark=bench,task=task,models=len(g))
        for key,name in [('D','Delta'),('B','Recuris')]:
            scores={m:int(x[key+'_official']) for m,x in g.items()}
            for m in sorted({x['model'] for x in ex}):
                row[name+'_'+m]=scores.get(m,'')
            row[name+'_mean']=statistics.mean(scores.values())
            row[name+'_ever_passed']=max(scores.values())
        by_task.append(row)
    tab('by-task.csv',by_task)
    assert len({x['source'] for x in rows})==len(rows)
    assert sum(int(x['actions']) for x in rows if x['group']!='other')==16542
    assert all(set(y['method'] for y in rows if y['pair']==x['pair'])=={'delta','recuris'} for x in ex)
    for x in pairs:
        d,r=[rr[x[k+'_id']] for k in 'DB']
        for f in ['benchmark','task','endpoint','cny','model','pair']:assert d[f]==r[f]
        assert d['revision']=='5e342ae55aae' and (r['revision']=='64b623381cde' or r['group']=='other')
        assert int(x['jointly_blocked'])==int(d['status']==r['status']=='B')
    for r in rows:
        if r['status']=='B':
            assert 0<=int(r['RR'])<=int(r['EE3'])<=1
            assert int(r['EE6'])<=int(r['EE3'])
            if r['group']!='other':
                assert int(r['EE3'])<=int(r['EE2'])<=1 and int(r['EE3'])<=int(r['EE24'])
        else:assert r['EE3']==r['RR']==''
    for r in csv.DictReader((OLD/'refined/pilot.csv').open(encoding='utf-8-sig')):
        p=rr[r['id']]
        assert (int(r['setback']),int(r['recovered']),int(r['actions']))==(int(p['b']),int(p['r']),int(p['actions']))
        assert int(int(r['progress'])>0)==int(p['EE2'] or 0)
    for m,k in [('D','delta'),('B','baseline')]:
        for f in ['EE2','EE3','RR','EE24']:
            assert sum(int(x[m+'_'+f]) for x in core)==s[f][k]
        assert sum(int(x[m+'_official']) for x in ex)==s['official'][k]
    tab('blocked50.csv',core)
    a=[x for x in core if x['D_EE3']!=x['B_EE3']]
    tab('discordant.csv',a)
    notes={'cross':dict(Counter(x['D_status']+x['B_status'] for x in ex)),
        'discordant_official':dict(Counter(x['D_official']+x['B_official'] for x in a)),
        'delayed_decision':{m:sum(int(x[m+'_EE24'])-int(x[m+'_EE3']) for x in core) for m in 'DB'},
        'pilot_screen_recall':sum(int(x['anchor_signal']=='True') for x in rows if x['group']=='pilot' and x['status']=='B')}
    for sub,qq in [('all',core),('swe_ds',[x for x in core if x['group']=='swe' and x['model']=='deepseek-flash'])]:
        for m in 'DB':
            q=[rr[x[m+'_id']] for x in qq];nr=[]
            for x in q:
                d=read(ROOT/'blind'/x['group']/(x['id']+'.json'))
                seq=[y for y in d['steps'][int(x['b']):] if not rejected(y)][:12]
                nr.append(sum(bool(re.match('^(read|grep|glob) ',cmd(y))) for y in seq))
            notes[sub+m]=dict(n=len(q),actions_median=statistics.median(int(t['actions']) for t in q),read_grep_glob_median=statistics.median(nr),decisions_median=statistics.median(int(t['decisions']) for t in q))
    print(notes);dump(ROOT/'audit-checks.json',notes)
    files=[p for p in ROOT.rglob('*') if p.is_file() and p.name!='checksums.json' and '__pycache__' not in p.parts and 'blind' not in p.parts]
    files+=[OLD/'refined/pilot.csv',OLD/'tb2/manifest.json',OLD/'tb2/turns.json',OLD/'tb2/traces.jsonl',OLD/'tb2/mapping.json']
    dump(ROOT/'checksums.json',{str(p.relative_to(ROOT.parent)):sha(p) for p in sorted(files)})
if __name__=='__main__':main()
