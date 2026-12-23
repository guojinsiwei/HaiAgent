"""One refit per paid batch. No fitted or historical task content enters validation."""
from engine import ROOT, digest, check, lines
from preflight_g2 import key
from plan8 import case
from learn8 import fit, replay, choose
from validation8 import fixed, fixed_audit
from trace8 import trace

def summarize(z):
    cfg=z['policy']['r6']['r7']
    out=dict(status=z['status'],action=cfg['arm'],job=key(z),features=None,observed=False,
             physical=z.get('physical',0))
    if z['status']!='scored':
        return dict(out,reason=z.get('reason','incomplete'))
    scores=z['candidate']
    out.update(score=scores['score'],tokens=scores['tokens'],versions=scores['versions'])
    try:
        journal=next((ROOT/'runs'/key(z)/'child/audit/kz').glob('*.jsonl'))
        out.update(trace(cfg,lines(journal)))
        shadow=choose(cfg,z['domain'],out['features'])['action'] if out['features'] else None
        out['prior_choice']=shadow
        if cfg['arm']=='learned':check(out['actual']==shadow,'policy drift')
    except (ValueError,KeyError,StopIteration,TypeError) as exc:
        out.update(status='error',reason='trace: '+str(exc))
    return out

def join(items,aliases=None):
    table={}
    for z in items:
        t=z['task']
        row=dict(task=t,group=z['row']['group'],domain=z['domain'],split=z['row']['split'],
                 opening=digest([z['prefix']['sha'],z['prefix']['state_sha'],z['environment']]))
        r=table.setdefault(t,dict(row))
        check(all(row[k]==r[k] for k in row) and z['slot'] not in r,'pair drift')
        r[z['slot']]=summarize(z)
    for t,src in (aliases or {}).items():
        r=table[t]
        check('learned' not in r and src in ('fixed','control'),'alias')
        r['learned']=dict(r[src],reused=src,physical=0)
    return list(table.values())

def update(pairs,previous):
    learned=fit(pairs)
    def index(rules):
        return {digest([r['domain'],r['when']]):r['action'] for r in rules}
    a,b=index(previous['rules']),index(learned['rules'])
    return dict(round=previous['round']+1,parent=digest(previous),dataset=digest(pairs),
        changes=sum(a.get(k)!=b.get(k) for k in a.keys()|b.keys()),**learned,
        fixed=fixed(pairs),fixed_comparison=fixed_audit(pairs),cross_validation=replay(pairs))

def validation(plan,model):
    check(model['round']==3,'unfinished training')
    cases=[];aliases={}
    for t in plan['validation']:
        desc=plan['descriptors'][t]
        d=desc['row']['benchmark']
        base=model['fixed'][d]
        cases.extend([case(desc,'continue',model,'control'),case(desc,base,model,'fixed')])
        rules=[x for x in model['rules'] if x['domain']==d]
        if not rules:
            aliases[t]='control'
        elif len(rules)==18 and all(x['action']==base and not x['preference'] for x in rules):
            aliases[t]='fixed'
        else:
            cases.append(case(desc,'learned',model,'learned'))
    return cases,aliases
