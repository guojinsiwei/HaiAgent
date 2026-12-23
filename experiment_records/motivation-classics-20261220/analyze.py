"""Separate command variation, human-coded semantic breadth, and real task outcomes."""
import csv,itertools,json,re,random,statistics
from pathlib import Path
from wire import ROOT,save,read,serial,sha
from probes import ARMS
from collections import defaultdict
from statistics import mean
def command(s):
    blocks=re.findall(chr(96)*3+r'bash\n(.*?)\n'+chr(96)*3,s,re.S)
    return blocks[0].strip() if len(blocks)==1 and blocks[0].strip() else ''
def dist(x,y):
    tok=lambda s:set(re.findall(r'[^\W\d_]\w*|\d+|[^\w\s]',s))
    a,b=tok(x),tok(y)
    return 1-len(a&b)/max(1,len(a|b))
def surface(cmds):
    valid=[c for c in cmds if c]
    ds=[dist(x,y) for x,y in itertools.combinations(valid,2)]
    return dict(valid=len(valid),distinct=len(set(valid)),distance=mean(ds) if ds else None)
def valid_pair_breadth(commands,annotations):
    # Equalize executable sample size at two without cherry-picking one pair.
    usable=[r for cmd,r in zip(commands,annotations) if cmd]
    if len(usable)<2:return None
    return mean(len({r['hypothesis'] for r in pair if r['discriminating']=='1'})
                for pair in itertools.combinations(usable,2))
def pair_stats(v):
    if not v:return dict(n=0)
    result=dict(n=len(v),delta=mean(v))
    if len(v)>1:
        rng=random.Random(20261220)
        x=sorted(mean(rng.choices(v,k=len(v))) for _ in range(10000))
        result.update(lo=x[249],hi=x[9749])
    return result
def summarize(rows):
    result={}
    for rival in ('ead','rb'):
        paired=defaultdict(lambda: defaultdict(list))
        for key,by in rows.items():
            if set(by)!=set(ARMS):continue
            for metric in ('valid','distinct','distance','hypotheses','discriminating','per_two_valid'):
                if any(by[arm].get(metric) is None for arm in ('fixed',rival)):continue
                paired[metric][key[0]].append(by[rival][metric]-by['fixed'][metric])
        result[rival]={metric:pair_stats([mean(z) for z in tasks.values()]) for metric,tasks in paired.items()}
    return result
def main():
    folder=ROOT/'analysis';folder.mkdir(exist_ok=True)
    codefile=folder/'adjudicated.csv'
    codes={}
    if codefile.exists():
        with codefile.open(encoding='utf-8-sig',newline='') as f:
            for r in csv.DictReader(f):
                if not r['hypothesis']:continue
                assert r['id'] not in codes and r['discriminating'] in ['0','1']
                assert r['hypothesis']!='NONE' or r['discriminating']=='0'
                codes[r['id']]=r
    blind=[];rows=defaultdict(dict);excluded=[];blindids=set()
    for t in read(ROOT/'plan.json')['tasks']:
        path=ROOT/'probes'/t/'done.json'
        if not path.exists():continue
        data=read(path)
        for c in data['cells']:
            arm,i=c['arm'],c['index']
            ss=c['samples']
            if len(ss)!=4:
                excluded.append([t,i,arm]);continue
            if arm=='fixed':
                ctx=read(ROOT/ss[0]['exchange'])['body']['messages'][1:]
                save(folder/'states'/f'{t}-{i}.json',ctx)
            cmds=[command(s['response']) for s in ss]
            obs=surface(cmds)
            for s,cmd in zip(ss,cmds):
                blindids.add(s['blind_id'])
                # JSONL is data only. Expose no solver labels, retrieved memories or scores.
                blind.append(dict(task=t,index=i,id=s['blind_id'],command=cmd))
            if all(s['blind_id'] in codes for s in ss):
                rs=[codes[s['blind_id']] for s in ss]
                labels=[r['hypothesis'] for r in rs]
                assert all(cmd or k=='NONE' for cmd,k in zip(cmds,labels))
                obs['hypotheses']=len(set(labels)-{'NONE'})
                obs['discriminating']=len({r['hypothesis'] for r in rs if r['discriminating']=='1'})
                obs['per_two_valid']=valid_pair_breadth(cmds,rs)
            rows[t,i][arm]=obs
    assert set(codes)<=blindids
    blind.sort(key=lambda r:(r['task'],r['index'],r['id']))
    (folder/'blind.jsonl').write_bytes(b''.join(serial(r)+b'\n' for r in blind))
    with (folder/'annotation-template.csv').open('w',newline='',encoding='utf-8') as f:
        out=csv.writer(f);out.writerow(['task','index','id','hypothesis','discriminating','justification'])
        for r in blind:out.writerow([r['task'],r['index'],r['id'],'','',''])
    summary=dict(contrast='arm minus fixed; within-task equal weights',paired=summarize(rows),
                 by_state={i:summarize({k:v for k,v in rows.items() if k[1]==i}) for i in (0,5)},
                 proposals=len(blind),annotated=len(codes),incomplete=excluded)
    save(folder/'statistics.json',summary)
    print(json.dumps(summary['paired'],ensure_ascii=False))
if __name__=='__main__':main()

