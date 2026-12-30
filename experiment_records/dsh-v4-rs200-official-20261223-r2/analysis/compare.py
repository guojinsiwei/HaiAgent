"""Action-level paired audit; identity labels are joined after evidence annotation."""
import csv
from slices import *
import statistics as st
PATS={'7324':'test_mark|test_collection','7080':'unittest_(?:lint|expand_modules)|test_self|ignore.path|recursive.ignore|expand_modules',
'4687':'test_computation|test_dataarray|test_dataset|where','7229':'test_computation|test_dataarray|test_dataset|where',
'6599':'test_computation|polyval|polyfit'}
def prod(c,o):
    paths=r'(?:^|/)(?:xarray/core|src/_pytest|pylint/lint)/[\w/]+\.py$'
    if c.startswith(('edit {','write {')):
        f=json.loads(c.split(' ',1)[1]).get('file_path','')
        return bool(re.search(paths,f) and ('successfully' in o or 'Wrote file' in o))
    if not re.search(r'(?:xarray/core|src/_pytest|pylint/lint)/[\w/]+\.py',c):return False
    if 'Traceback (most recent call last)' in o or 'SyntaxError:' in o:return False
    return bool(re.search(r'(?:\.write_text\(|open\(.{0,65},\s*["\x27]w["\x27]|sed\s+[-\w]*i\b.*(?:xarray/core|src/_pytest|pylint/lint)/)',c))
def test(t,c,o):
    return bool(not c.startswith(('read {','edit {','write {','grep {','glob {')) and re.search(r'\bpytest\b',c)
        and re.search(PATS[t],c,re.I) and re.search(r'\b\d+ (?:failed|passed)\b',o))
def metrics(t,v):
    seen=set();rep=0;ed=0;run=0;rr=0;win=0;bad={}
    for i,(_,c,o)in enumerate(v,1):
        k=(c.strip(),re.sub(r'(?m)(?:\[stderr\]\s*)?KZ_PIPESTATUS_V1:[0-9a-f]{32}:[^\r\n]*','',o).strip())
        if k[1] and k[1] not in ('(no output)','(no output, exit code 0)'):
            if k in seen:rep+=1
            seen.add(k)
        if prod(c,o):ed=ed or i
        if test(t,c,o):
            clean = not re.search(r'\b[1-9]\d* (?:failed|errors?)\b',o)
            if ed and i>ed:run=run or i
            if ed and i>ed and clean:win=win or i
            if clean and c in bad and any(prod(cc,oo)for _,cc,oo in v[bad[c]:i-1]):rr=rr or i
            if not clean and re.search(r'\b[1-9]\d* failed\b',o):bad[c]=i
    return dict(prod=ed,pytest=run,green=win,redgreen=rr,duplicates=rep)
def main():
    pairs,pre,rows=read()
    labels={i:(int(j),k) for p in Path('.').glob('labels*.tsv')for l in p.read_text(encoding='utf-8-sig').splitlines()if l for i,j,k in [l.split('\t')]}
    print('all',len(rows),'complete pairs',len(pairs))
    print('missing annotation',[(k,g[a]['blind'])for k,g in pairs.items()for a in ('delta_v4','rb')if g[a]['blind'] not in labels])
    items=[]
    for (_,t,n),g in pairs.items():
        w=min([100]+[len(g[a]['actions']) for a in ('delta_v4','rb')])
        for a in ('delta_v4','rb'):
            r=g[a]; z=r['actions']
            i,why=labels.get(r['blind'],(None,''))
            assert i is None or 0<=i<=min(12,len(z))
            items.append(dict(task=t,n=n,arm=a,attempt=r['meta']['attempt'],blind=r['blind'],early=i,
                matched=i if i is not None and i<=w else 0 if i is not None else None,
                why=why,window=w,**metrics(t,z[:w]),full_length=len(z),
                **{'full_'+k:v for k,v in metrics(t,z).items()},official=r['meta']['scored']))
    with open('effective.csv','w',encoding='utf-8-sig',newline='')as f:
        out=csv.DictWriter(f,fieldnames=list(items[0]));out.writeheader();out.writerows(items)
    for a in ('delta_v4','rb'):
        z=[x for x in items if x['arm']==a]
        print(a,len(z),'eligible=',sum(x['early']!=None for x in z),
            'diagnostic median=',st.median(x['early']for x in z if x['early']),
            'steps=',sum(x['window'] for x in z),'repeat=',sum(x['duplicates']for x in z))
        print({k:sum(bool(x[k]) for x in z) for k in ('early','matched','prod','pytest','green','redgreen','full_prod','full_pytest','full_green','full_redgreen','official')})
        print('per task (n,early,matched,test,official)',{t:[sum(1 for x in z if x['task']==t and (not k or x[k]))for k in (None,'early','matched','pytest','official')]for t in pre})
    for k in ('early','matched','pytest','full_pytest','official'):
        print(k,Counter((bool(x[k]),bool(y[k]))for x,y in zip(items[::2],items[1::2]) if x[k]!=None and y[k]!=None))
    for a in ('high','delta_v4','rb'):
        z=[r for r in rows.values()if r['a']==a]
        print(a,len(z),Counter((m['native'],m['end'],bool(m['endtools']),m['toolmatch'],m['exit'],m['limit'])for m in [r['meta']for r in z]),
            'changed',sum(r['meta']['changed'] for r in z),'median turns',st.median(r['turns'] for r in z),
            'no actions',sum(not r['actions']for r in z))
if __name__=='__main__':main()
