from prepare import *
def data():
    return [(f.stem,d) for f in sorted((ROOT/'blind/tb').glob('*.json')) if f.stem[0] in '89abcdef' and (d:=read(f))['hits']]
def cmd(a):
    c=a['cmd']
    try:
        m=json.loads(c[c.index('{'):]); c=m.get('command') or m.get('cmd') or c
    except:pass
    return ' '.join(str(c).split())
def short(s,w):
    s=' '.join(str(s).split())
    return s if len(s)<=w else s[:w*2//3]+'…'+s[-w//3:]
def mark(a):
    o=a['out']; ms=list(bad.finditer(o))
    if ms:return short(o[max(0,ms[-1].start()-18):ms[-1].end()+65],78)
    return short(o[-100:],75)
if __name__=='__main__':
    dd=data()
    if sys.argv[1]=='list':
        print('count',len(dd))
        for i,(k,d) in enumerate(dd):
            if not int(sys.argv[2])<=i<int(sys.argv[3]):continue
            print(i,k,d['task'],len(d['steps']),len(d['hits']))
            seen=set()
            for n in d['hits']:
                a=d['steps'][n-1];s=mark(a)
                if s in seen:continue
                seen.add(s);print(n,short(cmd(a),22),s)
                if len(seen)>=6:break
    else:
        for q in sys.argv[1:]:
            sp=q.split(':');idx=sp[0]; b=int(sp[1]); e=int(sp[2]) if len(sp)>2 else b+12; w=int(sp[3]) if len(sp)>3 else 76
            d=dd[int(idx)][1] if idx.isdigit() else read(ROOT/'blind/pilot'/(idx+'.json'))
            print(idx,d['task'])
            for a in d['steps'][b-1:e]:
                print(str(a['n'])+'/'+str(a['turn']),short(cmd(a),int(w*.85)),short(a['out'],w))
