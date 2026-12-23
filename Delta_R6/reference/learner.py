"""Online policy selection for the first semantic commitment; scores are paired by task."""
from collections import defaultdict
from statistics import median
ACTIONS=('contrast','deepen','native')
def choose(parent,history):
    out={}
    for state,action in parent.items():
        candidates=[x for x in ACTIONS if x!=action]
        trials=[x['child']['policy'][state] for x in history if x['status']=='matched' and
                x['split']=='train' and x['state']==state and x['parent']['policy'][state]==action]
        if state=='solo':candidates.reverse()
        out[state]=min(candidates,key=trials.count)
    return out

def learn(parent,history):
    cells=defaultdict(list)
    seen=set()
    for x in history:
        if x['split']!='train':raise ValueError('holdout reached optimizer')
        if x['task'] in seen:raise ValueError('duplicate task')
        seen.add(x['task'])
        if x['status']!='matched':continue
        state=x['state']
        if x['parent']['policy'][state]!=parent[state]: continue
        act=x['child']['policy'][state]
        if act==parent[state]:raise ValueError('identical intervention')
        cells[state,act].append(x)
    winners={};audit=[]
    for (state,act),rows in sorted(cells.items()):
        # Do not use same-scenario repetition as independent evidence of a gain.
        wins=losses=total=0
        common=[]
        for row in rows:
            a,b=row['parent'],row['child']
            wins+=int(b['score']>a['score']);losses+=int(b['score']<a['score'])
            total+=a['tokens']-b['tokens']
            if a['score'] and b['score']:common.append((a['tokens'],b['tokens']))
        savings=sum(a-b for a,b in common)
        med=median([(a-b)/a for a,b in common]) if common else 0
        independent=len({x['group'] if x['domain']=='appworld' else x['task'] for x in rows})
        criterion=None
        if independent>=3:
            if wins>=2 and wins>losses:criterion='success'
            elif wins==losses==0 and len(common)>=3 and med>=.05 and total>=0 and savings>=.05*sum(a for a,b in common):
                criterion='efficiency'
        audit.append(dict(state=state,candidate=act,incumbent=parent[state],n=len(rows),independent=independent,
                          wins=wins,losses=losses,common=len(common),joint_savings=savings,median=med,
                          token_savings=total,criterion=criterion))
        rank=((wins-losses)/len(rows),med,total/len(rows))
        if criterion and (state not in winners or rank>winners[state][0]): winners[state]=(rank,act)
    return {**parent,**{s:v[1] for s,v in winners.items()}},audit
