from wire import *
import concurrent.futures,itertools,collections
os.umask(0o077)
d=ROOT/'validate/dispersion'
cfg=read(ROOT/'validate/checked.json')
def one(n):
    t=[.3,1.2,1.2,.3][n%4]
    c=Client(d/str(n),'check','sampling-effect',cfg,cap=1)
    ans=c.ask([dict(role='system',content='Give ONLY the list in lower case with spaces, no explanation.'),dict(role='user',content='Invent eight unrelated five-letter English nouns to illustrate a vocabulary lesson. Avoid names.')],t,n,'sampling_check',90,1)
    r=json.loads(c.journal.read_bytes().splitlines()[-1])
    assert r['stat']['completion']<=len(ans.encode())+6
    return dict(i=n,t=t,words=re.findall('[a-z]+',ans.lower()),version=r['version'],model=r['model_returned'],fingerprint=r['system_fingerprint'],tokens=r['stat']['completion'])
if not (d/'results.json').exists():
    with concurrent.futures.ThreadPoolExecutor(4) as e:items=list(e.map(one,range(20)))
    save(d/'results.json',items)
else:items=read(d/'results.json')
for t in [.3,1.2]:
    g=[x['words'] for x in items if x['t']==t]
    print(t,'first',len(set(x[0] for x in g)),'vocab',len(set(sum(g,[]))),'mean-overlap',sum(len(set(a)&set(b)) for a,b in itertools.combinations(g,2))/45,flush=True)

