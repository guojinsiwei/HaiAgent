"""Choose only missing training interventions. No historical score used to pick tasks."""
import json
from engine import ROOT,check,read,digest,NATIVE,prefix_info
import train
from learn_r6 import fit,predict

def by_action(row):
    return {row[arm]['policy'][row['state']]:row[arm] for arm in ('parent','child')}

def feedback(rows):
    failures={}
    for x in rows:
        for arm in ('parent','child'):
            log=next((ROOT.parent/x['path']/arm/'audit/kz').glob('*.jsonl'))
            with log.open() as f:
                for line in f:
                    if '"r5_policy_update"' not in line:continue
                    e=json.loads(line)
                    if (e['event']=='r5_policy_update' and e['context']=='inspection' and
                        e['action']=='stay' and e['reason']=='repeat_outputs' and e['reward']<0):
                        failures.setdefault(x['domain'],set()).add(x['group'])
    return {k:sorted(v) for k,v in failures.items()}

def anchor(r):
    a=ROOT.parent/r['path']
    check(a.resolve()==a and a.relative_to(ROOT.parent).parts[0].startswith('delta-r52-train-20261215-'),'path')
    x=read(a/'outcome.json')
    check(x['status']=='matched' and x['task']==r['task'] and x['split']=='train' and
          x['experiment']==r['experiment'] and x['group']==r['group'] and x['state']==r['state'],'origin')
    p=prefix_info(a/'parent/audit')
    check(x['prefix']==p and p['state']==r['state'],'prefix costs')
    for arm in ('parent','child'):
        check(all(x[arm][k]==v for k,v in r[arm].items()),'changed baseline')
    return a/'parent/audit',p,x

def scenarios(rows):
    learned=fit(rows)
    reviews=feedback(rows)
    items=[]
    for r in sorted(rows,key=lambda r:digest(r['task'])):
        d=r['domain']
        action_map=by_action(r)
        if d=='appworld':
            # Refit with the original scenario removed before selecting a missing control.
            if 'native' in action_map:continue
            policy=fit([x for x in rows if x['group']!=r['group']])
            target=predict(policy,d,r['state'],r['context'])
            if target=='native' or target not in action_map:continue
            mode='control'
        elif d=='swegym':
            if 'native' not in action_map:continue
            # A pre-registered transfer probe, never reported as an approved SWE rule.
            target=predict(learned,'appworld',r['state'],r['context'])
            if target=='native' or target in action_map:continue
            mode='transfer'
        else:raise ValueError(d)
        review=mode=='transfer' and len(set(reviews.get(d,[]))-{r['group']})>=3
        items.append(dict(task=r['task'],mode=mode,review=review,target=target))
    return items,reviews

def prepare(r,item,learned,gen):
    row,=[z for z in train.available(train.pool()) if z['id']==r['task']]
    check(row['split']=='train' and row['group']==r['group'] and row['id']==item['task'],'training boundary')
    audit,p,x=anchor(r)
    action=item['target']
    rules=[]
    if item['mode']!='control':
        source='appworld' if item['mode']=='transfer' else r['domain']
        check(predict(learned,source,r['state'],r['context'])==action,'rule changed')
        rules=[dict(rule,domain=r['domain']) for rule in learned['rules']
               if rule['domain']==source and rule['state']==r['state']]
    expected='native' if item['mode']=='control' else action
    origin=dict(experiment=x['experiment'],prefix_sha256=p['sha'],state_sha256=p['state_sha'])
    program=dict(mode=item['mode'],state=r['state'],context=r['context'],expected=expected,
                 generation=gen,rules=rules,review=item['review'],origin=origin)
    policy={**NATIVE,r['state']:expected,'r6':program}
    return row,policy,audit,p,x

def after(rows,results):
    # Preserve independent deepen comparisons for future analyses. Refit the
    # contrast-v-native table on a single balanced pair per task.
    taken={};compound=[]
    for z in results:
        if z['status']!='matched':continue
        check(z['task'] not in taken,'duplicate feedback')
        taken[z['task']]=z
    rebuilt=[]
    for r in rows:
        if r['task'] not in taken:
            rebuilt.append(r);continue
        z=taken[r['task']]
        check(z['split']=='train' and z['group']==r['group'] and z['context']==r['context'] and
              z['state']==r['state'] and z['origin']==r['experiment'],'inconsistent evidence')
        if z['requested']:
            compound.append(r['task']);rebuilt.append(r);continue
        action=z['new']['policy'][r['state']]
        actions=by_action(r)
        check(action not in actions,'repeat action')
        actions[action]=z['new']
        check('native' in actions and z['target'] in actions and z['target']!='native','missing counterfactual')
        rebuilt.append(dict(r,parent=actions['native'],child=actions[z['target']]))
    check(set(taken)<={r['task'] for r in rows},'unknown task')
    return rebuilt,compound
