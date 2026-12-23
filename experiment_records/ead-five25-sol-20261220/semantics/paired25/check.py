"""Cross-check coverage vs diagnostic utility. Inputs contain no scores."""
from analyze_live import H,read,csvout
from collections import Counter
from statistics import mean
import csv
def rows(n):
    with (H/n).open(encoding='utf-8-sig')as f:return list(csv.DictReader(f))
def run():
    proposals=rows('fork_metrics.csv'); live=rows('live_pairs.csv')
    allf=read('forks.json')['rows'];links=rows('fork_labels.csv')
    assert len({v['blind']for v in allf})==len(links)==len(allf)
    assert len(links)==892 and len(rows('live_labels.csv'))==687
    checks=[]
    for step in (1,6):
        byphase=[r for r in proposals if int(r['step'])==step]
        for threshold in (2,3,4):
            common=sorted(t for t in {z['task']for z in byphase} if all(int(z['valid'])>=threshold and int(z['sampled'])==4 for z in byphase if z['task']==t))
            for a in read('forks.json')['arms']:
                g=[z for z in byphase if z['arm']==a and z['task']in common]
                assert len(g)==len(common)
                calls=[v for v in allf if v['index']==step-1 and v['arm']==a and v['task']in common]
                assert len(calls)==4*len(g)
                if step==6:assert all(not v['native']for v in calls)
                checks.append(dict(step=step,min_valid=threshold,arm=a,n_tasks=len(g),temp=calls[0]['T'],
                    valid=sum(int(x['valid'])for x in g),d_proposals=sum(int(x['targeted'])for x in g),
                    d_tasks=sum(int(x['targets'])>0 for x in g),two_d_tasks=sum(int(x['targets'])>=2 for x in g),
                    two_dir_tasks=sum(int(x['directions'])>=2 for x in g),
                    **{k:mean(float(x[k])for x in g)for k in ('cmd_diff','dir_diff','breadth_two_valid','two_tests')}))
    csvout('sensitivity.csv',checks)
    results=[]
    for mode in ('rounds','matched'):
        for subset in ['sweverified','swepro','appworld','longcli','tb21','all']:
            for a in ['delta_v4','ead']:
                g=[v for v in live if v['window']==mode and v['arm']==a and (subset=='all' or v['task'].split(':')[0]==subset)]
                assert len(g)==(25 if subset=='all'else 5)
                results.append(dict(window=mode,subset=subset,arm=a,n=len(g),**{k:sum(int(x[k])for x in g)for k in list(g[0])[3:]}))
    csvout('by_benchmark.csv',results)
    data=read('snapshot.json')
    actions={(v['trial'],str(e['id'])):e for v in data['rows'] for y in v['steps'] for e in y['actions']}
    recon=sum('semantic_reconnaissance_required'in actions[x['trial'],x['position']]['out'] for x in rows('live_labels.csv') if x['arm']=='delta_v4'and x['label']=='B0')
    print('Delta opening gate',recon)
    for r in checks:
        if r['min_valid']==2:print(r['step'],r['arm'],r['n_tasks'],r['d_tasks'],r['two_d_tasks'],r['two_dir_tasks'])
if __name__=='__main__':run()
