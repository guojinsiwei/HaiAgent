"""Trace-supported exceptions to the native semantic exploration policy.

Only R8 randomized train assignments are admitted. A gain may nominate a
change, never promote it without held-out evaluation. No model calls here.
"""
from collections import defaultdict, Counter
if __package__:
    from . import learn8 as base
else:
    import learn8 as base


def follow_through(log, audited):
    """A planner verdict alone does not establish which route the solver used."""
    if not audited.get('reviewed') or audited.get('outcome') not in ('support','refute'):
        return False
    markers=[(i,e) for i,e in enumerate(log) if e['event']=='r7_route_decision']
    if len(markers)!=1:
        return False
    i,decision=markers[0]
    if not decision.get('to') or decision.get('observation')!=audited.get('observation'):
        return False
    for e in log[i+1:]:
        if e['event']=='semantic_planner_started':
            return False
        if e['event']!='outcome':
            continue
        r=e.get('evidence') or {}
        if not r.get('semanticRoute'):
            continue
        return bool(r['semanticRoute']==decision['to'] and r.get('executed') and r.get('complete')
            and not any(r.get(k) for k in ('nativeToolError','aborted','timedOut','signal','jobStage')))
    return False


def path(b):
    if b.get('actual')!=b['action'] or b.get('delivered') is not True or b.get('observed') is not True:
        return None
    if b.get('cited') is True:
        return 'memory_check'
    if b.get('followed') is True and b.get('reviewed') and b.get('outcome') in ('support','refute'):
        return 'context_review'
    return None


def linked(b):
    return path(b) is not None


def gain(r):
    a,b=r['control'],r['candidate']
    if not linked(b) or not b['score']:
        return None
    if not a['score']:
        return 'accuracy'
    if b['tokens'] <= (1-base.SAVING)*a['tokens']:
        return 'efficiency'


def state(b):
    return tuple(b['features'][k] for k in base.FEATURES)


def propose(samples):
    # Evaluate all assignments, including missed checks. Attribute upside
    # only on examples that show both the execution and the improvement.
    stats=base._paired(samples)
    groups={s['group'] for s in samples if gain(s)}
    wins={s['group'] for s in samples if gain(s)=='accuracy'}
    stats.update(paths=dict(Counter(path(s['candidate']) or 'unlinked' for s in samples)),
                 linked=sum(linked(s['candidate']) for s in samples),
                 gain_groups=len(groups),win_groups=len(wins))
    if stats['losses']:
        return 'regression',stats
    if stats['groups']<2:
        return 'sparse',stats
    if wins:
        return 'accuracy',stats
    if (len(groups)>=2 and (stats['common_saving'] or 0)>=base.SAVING and
        (stats['median_group_saving'] or 0)>=base.SAVING and
        stats['candidate']['tokens']<=stats['control']['tokens']):
        return 'efficiency',stats
    return 'insufficient_linked_gain',stats


def fit(pairs):
    rows=base._rows(pairs,None)
    exact=defaultdict(list)
    pooled=defaultdict(list)
    for r in rows:
        b=r['candidate']
        if not base._complete(r) or not b['features']:
            continue
        m,v,p=state(b)
        exact[r['domain'],m,v,p,b['action']].append(r)
        # A ready rival may become deferred. Progress and memory validity
        # never back off, and no action is exported to an unseen state.
        pooled[r['domain'],m,p,b['action']].append(r)
    archive=[]
    choices=defaultdict(list)
    for (d,m,v,p,action),local in sorted(exact.items()):
        result,s=propose(local)
        scope='exact'
        if result=='sparse' and any(gain(r) for r in local):
            result,s=propose(pooled[d,m,p,action])
            scope='shared_progress'
        when=dict(memory=m,rival=v,progress=p)
        archive.append(dict(domain=d,when=when,action=action,result=result,scope=scope,stats=s))
        if result not in ('accuracy','efficiency'):
            continue
        # Preserve the alternatives. An unresolved tie leaves the parent intact.
        rank=(result=='accuracy',s['win_groups'],s['gain_groups'],s['paired_delta'],
              s['common_saving'] or 0)
        choices[d,m,v,p].append((rank,dict(domain=d,when=when,action=action,preference={})))
    rules=[]
    for options in choices.values():
        options.sort(key=lambda o:o[0], reverse=True)
        if len(options)==1 or options[0][0]!=options[1][0]:
            rules.append(options[0][1])
    assignments=[dict(domain=d,action=a,**base._paired([r for r in rows
        if r['domain']==d and r['candidate']['action']==a]))
        for d in base.DOMAINS for a in base.ACTIONS]
    return dict(rules=rules,audit=dict(stage='candidate_only',tasks=len(rows),
        paired=sum(base._complete(r) for r in rows),candidates=archive,assignments=assignments))


def forecast(frozen, fixed, next_batch):
    """Paired differences for subsequent randomized blocks, never impute a score.

    Each trial action has marginal probability 1/2 under the frozen design.
    The two rollouts may reach different states. Estimate a contrast using
    the candidate's pre-intervention context and the common Continue baseline.
    No standard errors are claimed from the blocked assignments.
    """
    rows=base._rows(next_batch,None)
    marks=Counter()
    totals=defaultdict(float)
    groups=defaultdict(float)
    for r in rows:
        if not base._complete(r):
            marks['incomplete']+=1
            continue
        marks['pairs']+=1
        d,b,a=r['domain'],r['candidate'],r['control']
        if not b['features']:
            marks['no_opportunity']+=1
            continue
        choice=base.choose(frozen,d,b['features'])['action']
        match=int(b['action']==choice)
        ref=int(b['action']==fixed[d])
        marks['differ' if choice!=fixed[d] else 'agree']+=1
        marks['selected']+=int(choice!='continue')
        marks['linked']+=match*int(linked(b))
        if choice!=fixed[d] and not (match or ref):
            marks['unsupported_difference']+=1
        for metric in ('score','tokens'):
            diff=b[metric]-a[metric]
            totals[metric+'_vs_native']+=2*match*diff
            totals[metric+'_vs_fixed']+=2*(match-ref)*diff
        groups[d,r['group']]+=2*(match-ref)*(b['score']-a['score'])
    complete=marks['pairs'] and not marks['incomplete']
    return dict(counts=dict(marks),estimate_per_task={k:v/marks['pairs'] for k,v in totals.items()}
                if complete else None,net_groups_vs_fixed=dict(positive=sum(x>0 for x in groups.values()),
                negative=sum(x<0 for x in groups.values())),diagnostic_only=True)
