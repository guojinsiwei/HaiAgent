"""Risk of a repeated observation under the original exploration policy.

Only train trajectories can create a rule. A real train intervention can
withdraw it, but never receives positive credit merely for being delivered.
"""
from collections import Counter, defaultdict

KINDS = ('cycle', 'interleaved', 'revisit')


def ensure(condition, reason):
    if not condition:
        raise ValueError(reason)


def trace(events):
    """Join a single intervention by anchor, revision, route and actual receipt."""
    by_name = defaultdict(list)
    for e in events:
        by_name[e['event']].append(e)
    def one(name):
        rows = by_name['r6_review_' + name]
        ensure(len(rows) <= 1, 'duplicate review ' + name)
        return rows[0] if rows else None
    request, outcome, message, executed, feedback = map(one, (
        'requested', 'outcome', 'delivered', 'executed', 'feedback'))
    stages = [bool(request), bool(outcome and outcome['accepted']), bool(message),
              bool(executed), bool(feedback)]
    ensure(stages == sorted(stages, reverse=True), 'missing predecessor')
    result = dict(zip(('requested', 'accepted', 'delivered', 'executed', 'feedback'), stages))
    if not request:
        ensure(not outcome, 'unbound outcome')
        return result
    anchor = request['anchor']
    ensure(request['kind'] in KINDS, 'unknown trigger')
    result.update(kind=request['kind'], anchor=anchor, attempts_failed=len(by_name['r6_review_attempt_failed']))
    if outcome:
        ensure(outcome['anchor']==anchor and request['route']==outcome['from'], 'wrong anchor')
    if not stages[1]:
        return result
    ensure(outcome['revision']==request['revision']+1 and
           outcome['action']==('stay' if request['route']==outcome['to'] else 'switch'), 'wrong revision')
    result['action'] = outcome['action']
    for e in (message, executed, feedback):
        if e:
            ensure(all(e[k]==outcome[k] for k in ('anchor','revision','to','action')), 'broken chain')
    for e in (executed, feedback):
        if not e:
            continue
        receipts = [z['evidence'] for z in by_name['outcome'] if z.get('evidence',{}).get('id')==e['evidence_id']]
        ensure(len(receipts)==1, 'missing tool result')
        raw = receipts[0]
        ensure(raw['semanticRoute']==outcome['to'] and raw['callId']==e['callId'] and raw['complete']
               and raw['executed'] and not raw.get('nativeToolError') and not raw.get('jobStage')
               and int(raw['id'][1:])>int(anchor[1:]), 'wrong tool binding')
    if feedback:
        ensure(feedback['kind']==request['kind'] and feedback['signal'] in
               ('check_passed','workspace_change','failed_action','repeat','different_observation'),'bad feedback')
        result.update(signal=feedback['signal'],steps=feedback['steps'])
    return result


def fit_review(history, screened, feedback=(), exclude=None):
    index = {r['task']:r for r in history}
    ensure(len(index)==len(history) and all(r['split']=='train' and r['status']=='matched'
           for r in history), 'only matched training data')
    labels, seen = defaultdict(list), set()
    for arm in screened:
        task = arm['task']
        h = index[task]
        key = task, arm['arm']
        ensure(key not in seen and key[1] in ('parent','child'), 'duplicate or unknown arm')
        seen.add(key)
        if h['group']==exclude:
            continue
        ensure(len({q['kind'] for q in arm['hits']})==len(arm['hits']), 'duplicate screen')
        for q in arm['hits']:
            ensure(q['kind'] in (*KINDS,'fresh') and type(q['repeat']) is bool, 'invalid label')
            labels[h['domain'],q['kind']].append((h['group'],q['repeat']))
    ensure(len(seen)==2*len(history), 'incomplete screen')
    effects, used = defaultdict(list), set()
    for trial in feedback:
        task = trial['task']
        h = index[task]
        ensure(task not in used and trial['split']=='train' and trial['group']==h['group']
               and trial['origin']==h['experiment'], 'unbound or duplicated feedback')
        used.add(task)
        if h['group']==exclude or trial['status']!='scored':
            continue
        t = trial['trace']
        if not t['requested']:
            continue
        ensure(t['kind'] in KINDS and trial['score'] in (0,1) and trial['baseline'] in (0,1),'bad outcome')
        ensure(any(h[a]['policy'][h['state']]==trial['first_action'] and h[a]['score']==trial['baseline']
                   for a in ('parent','child')), 'unmatched opening')
        effects[h['domain'],t['kind']].append(trial)
    rules, audit = {}, []
    for d in sorted({r['domain'] for r in history}):
        rules[d]=[]
        for kind in KINDS:
            pos, ref = labels[d,kind], labels[d,'fresh']
            groups={g for g,_ in pos}
            def rate(rows, held):
                y=[v for g,v in rows if g!=held]
                return sum(y)/len(y) if y else None
            folds=[(rate(pos,g),rate(ref,g)) for g in [None,*sorted(groups)]]
            # Learn a risk signal, not a causal effect. One repo may not carry it.
            supported=len(groups)>=3 and all(a is not None and b is not None and
                a>=.35 and a-b>=.15 for a,b in folds)
            trials=effects[d,kind]
            # A matched opening is not a matched later state. Treat regressions
            # only as a conservative veto and never as a causal estimate.
            veto=any(t['score']<t['baseline'] for t in trials)
            failures={t['group'] for t in trials if t['trace'].get('signal') in
                      ('failed_action','repeat') or not t['trace']['executed']}
            if supported and not veto and len(failures)<2:
                rules[d].append(kind)
            audit.append(dict(domain=d,kind=kind,arms=len(pos),groups=len(groups),
                              risk=folds[0][0],reference=folds[0][1],supported=supported,
                              official_veto=veto,failed_groups=len(failures),requested=len(trials),
                              signals=dict(Counter(t['trace'].get('signal','unresolved') for t in trials))))
    return dict(rules=rules,audit=audit)
