"""Audit the first context decision without treating a proposal as execution."""
import json
import re


def check(ok, message):
    if not ok:
        raise ValueError(message)


def matches(ev, locator):
    raw=ev['command']
    if ev['tool']!='bash':
        raw=raw.removeprefix(ev['tool']+' ').lstrip()
    if raw.lstrip().startswith(('[','{')):
        fields=json.loads(raw)
        return isinstance(fields,dict) and any(isinstance(fields.get(k),str) and locator in fields[k]
            for k in ('path','file','filePath','file_path','pattern','command','query','include','glob'))
    return locator in raw


def valid(ev):
    return ev['executed'] and ev['complete'] and not any(ev.get(k) for k in
        ('nativeToolError','jobStage','timedOut','aborted','signal'))


def trace(config,log):
    try:
        return _trace(config,log)
    except (KeyError,TypeError,AttributeError,IndexError) as err:
        raise ValueError('malformed R8 trace: '+str(err)) from err


def _trace(config,log):
    arm=config['arm']
    check(config['domain'] in ('appworld','swegym') and config['at']=='context' and
          arm in ('learned','continue','contrast','deepen'),'config')
    stages=['train_decision','r7_decision','r7_prediction','r8_memory_link','r7_delivered',
            'r7_observed','r7_reconsider','r7_route_decision']
    pos={}
    for i,x in enumerate(log):
        k=x['event']
        if k in stages or k in ('r7_abstained','r8_probe_expired'):
            check(k not in pos,'duplicate '+k)
            pos[k]=i
    def event(k):
        return log[pos[k]]
    seen=[k for k in pos if k in stages]
    check(seen==stages[:len(seen)],'event order')
    out=dict(features=None,actual=None,proposed=False,delivered=False,observed=False,cited=False,
             reviewed=False,deferred=[e['reason'] for e in log if e['event']=='r8_deferred'])
    if 'train_decision' in pos:
        check(event('train_decision')['action']=='native','opening intervention')
    if 'r7_decision' not in pos:
        check(len(seen)==len(pos),'orphan event')
        return out
    d=event('r7_decision')
    f=d['features']
    check(set(f)=={'memory','rival','progress'} and f['memory'] in ('applicable','recheck') and
          f['rival'] in ('ready','deferred','none') and f['progress'] in ('advancing','blocked','unknown'),'features')
    action,pref=arm,config.get('preference',{})
    if arm=='learned':
        r=next((r for r in config['rules'] if r['domain']==config['domain'] and r['when']==f),{})
        action,pref=r.get('action','continue'),r.get('preference',{})
    check(action in ('deepen','contrast','continue') and d['arm']==arm and d['at']=='context' and
          d.get('generation')==config.get('generation') and d['action']==action and
          d['preference']==pref and re.fullmatch('[a-f0-9]{64}',d['contextHash']),'wrong decision')
    ids={x['evidence']['id']:x['evidence'] for x in log[:pos['r7_decision']]
         if x['event'] in ('outcome','background_job_evidence') and x.get('evidence')}
    anchor=ids[d['anchor']]
    check(valid(anchor) and anchor['semanticRoute'] and anchor['after'].startswith('sha256:') and
          d['anchor'] in d['observations'] and set(d['observations'])<=ids.keys() and
          d['revision']>=1 and d['memories'] and
          all(m['decision'] in ('apply','recheck') and re.fullmatch('M[1-9][0-9]*',m['id'])
              for m in d['memories']),'invalid context')
    out.update(features=f,actual=action,contextHash=d['contextHash'],anchor=d['anchor'])
    def linked(e):
        return all(e[k]==d[k] for k in ('anchor','revision','route'))
    if action=='continue':
        check(len(pos)==2,'continue intervention')
        return out
    if 'r7_abstained' in pos:
        check(len(pos)==3 and pos['r7_abstained']>pos['r7_decision'] and
              linked(event('r7_abstained')),'invalid abstention')
        out.update(abstained=event('r7_abstained')['reason'])
        return out
    if 'r8_probe_expired' in pos:
        e=event('r8_probe_expired')
        check(pos['r8_probe_expired']>pos['r7_delivered'] and 'r7_observed' not in pos and
              e['anchor']==d['anchor'] and e['revision']==d['revision'],'invalid expiry')
        out.update(expired=e['reason'])
    if 'r7_prediction' not in pos:
        return out
    proposal=event('r7_prediction')
    trial=proposal['trial']
    m=trial['memory']
    check(linked(proposal) and proposal['action']==action and proposal['contextHash']==d['contextHash']
          and trial['basis'] in d['observations'] and (m is None or m in d['memories']) and
          trial['axis'] in ('target','hypothesis','mechanism') and
          trial['tool'] in ('read','grep','glob','bash') and 3<=len(trial['locator'])<=100,'prediction')
    out.update(proposed=True,axis=trial['axis'],memory=m)
    l=event('r8_memory_link')
    check(linked(l) and l['memory']==m and l['basis']==trial['basis'] and
          l['assessment']==('cited' if m else 'not_cited') and bool(l['source_ids'])==bool(m)
          and set(l['source_ids'])<=ids.keys(),'memory link')
    out.update(cited=bool(m))
    if 'r7_delivered' not in pos:
        return out
    delivery=event('r7_delivered')
    check(linked(delivery) and delivery['messageId'] and delivery['action']==action and
          delivery['contextHash']==d['contextHash'],'delivery')
    out.update(delivered=True)
    if 'r7_observed' not in pos:
        return out
    o=event('r7_observed')
    rows=[e['evidence'] for e in log[pos['r7_delivered']+1:]
          if e['event']=='outcome' and e.get('evidence') and e['evidence']['id']==o['id']]
    check(len(rows)==1 and linked(o),'receipt identity')
    ev=rows[0]
    check(valid(ev) and ev['callId']==o['callId'] and ev['semanticRoute']==d['route'] and
          ev['tool']==o['tool']==trial['tool'] and matches(ev,trial['locator']) and
          int(ev['id'][1:])>int(d['anchor'][1:]) and
          ev['before']==ev['after']==anchor['after'],'receipt')
    out.update(observed=True,observation=ev['id'])
    if 'r7_reconsider' in pos:
        r=event('r7_reconsider')
        check(r['anchor']==d['anchor'] and r['revision']==d['revision'] and r['id']==ev['id'],'reconsider')
    if 'r7_route_decision' in pos:
        r=event('r7_route_decision')
        check(r['anchor']==d['anchor'] and r['observation']==ev['id'] and
              r['from']==d['route'] and r['revision']==d['revision']+1 and
              r['action']==('stay' if r['to']==d['route'] else 'switch') and
              r['result'] in ('support','refute','inconclusive','unreported'),'route review')
        out.update(reviewed=True,outcome=r['result'],route=r['action'])
    return out
