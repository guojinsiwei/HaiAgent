from wire import *
import concurrent.futures
os.umask(0o077)
d=ROOT/'validate/canary'
cfg=read(ROOT/'validate/checked.json')
def one(n):
    t=[0.,1.2,.3,1.2,0.,1.2,.3,1.2,0.,1.2,0.,1.2][n]
    c=Client(d/str(n),'check','temperature-repetition',cfg,cap=1)
    ans=c.ask([dict(role='system',content='Answer with just a short list, no explanation.'),dict(role='user',content='Pick three distinct common fruits. Lowercase, separated by commas.')],t,n,'temperature_check',70,1)
    r=json.loads(c.journal.read_bytes().splitlines()[-1])
    assert r['stat']['completion']<=len(ans.encode())+6
    return dict(i=n,t=t,out=sha(ans.encode()),version=r['version'],model=r['model_returned'],fingerprint=r['system_fingerprint'],tokens=r['stat']['completion'])
if not (d/'results.json').exists():
    with concurrent.futures.ThreadPoolExecutor(3) as e:items=list(e.map(one,range(12)))
    save(d/'results.json',items)
else:items=read(d/'results.json')
print([(t,len({a['out'] for a in items if a['t']==t}),sum(a['t']==t for a in items)) for t in [0.,.3,1.2]],{(i['model'],i['version'],i['fingerprint']) for i in items})

