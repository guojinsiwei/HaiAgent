"""No weights for usage, adoption, retries, or any intermediate progress signal."""
from collections import Counter

def require(condition,msg):
    if not condition:raise ValueError(msg)

def report(rows,arms,split):
    require(arms[0]=='native' and len(set(arms))==len(arms),'arm labels')
    seen=set()
    valid=[]
    for r in rows:
        require(r['split']==split and r['task'] not in seen,'duplicate or incorrect phase')
        seen.add(r['task'])
        group=[r['cases'][a] for a in arms]
        for c in group:
            require(c['task']==r['task'] and c['status'] in ('error','scored'),'context')
            if c['status']=='scored':
                require(type(c['score']) is int and c['score'] in (0,1),'official grade')
        require(len({c['job'] for c in group})==len(group),'reused attempt')
        if not all(c['status']=='scored' for c in group):continue
        require(len({c['environment'] for c in group})==1,'environment mismatch')
        valid.append(r)
    def counts(arm):
        diff=Counter(r['cases'][arm]['score']-r['cases']['native']['score'] for r in valid)
        return dict(passed=sum(r['cases'][arm]['score'] for r in valid),won=diff[1],lost=diff[-1],tied=diff[0])
    return dict(assigned=len(rows),matched=len(valid),missing=len(rows)-len(valid),
               by_domain=dict(Counter(r['domain'] for r in valid)),arms={k:counts(k) for k in arms})

def select(rows,arms,incumbent):
    require(incumbent in arms and len(arms)>=3,'missing parent or candidates')
    result=report(rows,arms,'train')
    wins=lambda a:result['arms'][a]['passed']
    # A tie with the incumbent never replaces it. Predeclare challenger order.
    best=max([a for a in arms if a!='native'],key=wins)
    enough=result['matched']>=4 and len(result['by_domain'])==2
    winner=incumbent
    if enough:
        winner=max(dict.fromkeys([incumbent,*arms]),key=wins)
    return dict(result,selected=winner,challenger=best,adequate=enough,
                changed=winner!=incumbent)
