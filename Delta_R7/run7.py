"""R7 pilot. Four training repositories, settled Continue controls, two new arms."""
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from pathlib import Path
import fcntl
import os
import sys
import time
import traceback

import engine
import train
from admission import Admission
from engine import ROOT, read, lines, save, digest, check, gate, SOURCE, NATIVE
from freeze_g2 import GEN, R6
from protocol_r6 import anchor
from preflight_g2 import key, signature
from launch_g2 import execute
from run61 import LIMITS, offline, verified, stopped, freeze
from stage import SOURCE as PARENT, CAMPAIGN
from learn import fit, replay
from feedback7 import audit, summarize

FIRST=ROOT.parent/'delta-r7-20261216'
PATCH=ROOT.name=='delta-r71-20261216'
PILOT='39a337dc53386941c4ff6b000c18a1664e7f98e7d2ce26b3bebd885be9bc1ef8'


def repair_cases(cases):
    check(digest(read(FIRST/'campaign.json'))==PILOT,'pilot drift')
    selected=[]
    for c in cases:
        source=FIRST/'runs'/key(c)
        check(read(source/'source.json')['case']==c,'unexpected previous arm')
        a=source/'child/audit'
        if c['task'].endswith('modin-7200'):
            events=lines(next((a/'kz').glob('*.jsonl')))
            check(any(e['event']=='r7_abstained' and e['reason']=='invalid_proposal'
                      for e in events) and not any(e['event']=='r7_delivered' for e in events),
                  'no rejected proposal')
            selected.append(c)
        elif c['task'].endswith('pandas-50627') and c['action']=='deepen':
            z=read(source/'outcome.json')
            requests=lines(a/'provider-events.jsonl')
            check(z['status']=='error' and z.get('reason')=='gpt_failed_missing_usage' and
                  not (a/'official.json').exists() and
                  [e['error_code'] for e in requests if e['event']=='response']==['server_error']
                  and sum(e['event']=='request' for e in requests)==1 and
                  any(e['event']=='reconciliation_required' for e in requests),
                  'fault or settlement state changed')
            # Preserve the original reservation. This is a new independent job
            # from the clean, verified fork with no tool output from the error.
            selected.insert(0,c)
    check(len(selected)==3,'repair scope')
    return selected


def occupied():
    if not PATCH:return 0
    p=read(FIRST/'progress.json')
    if p['status'] in ('complete','needs_inspection') and not p['active']:return 0
    if p['status']!='running' or time.time()-p['time']>100:return 4
    return min(4,len(p['active']))

def held():
    return stopped() or any((p/'HOLD').exists() for p in (FIRST,PARENT, PARENT.parent/'delta-r611-20261216',
                                                         PARENT.parent/'delta-r61-20261216'))

def controls():
    history=read('history-r6.json')
    check(digest(history)==read(R6/'campaign.json')['history'], 'changed training data')
    pool={r['id']:r for r in train.available(train.pool()) if r['split']=='train'}
    groups=set()
    for r in sorted(history['rows'],key=lambda z:digest(z['task'])):
        if (r['domain']!='swegym' or r['state']!='rival' or r['group'] in groups or
            r['task'] not in pool or r['parent']['policy']['rival']!='native'):
            continue
        a,p,x=anchor(r)
        task=r['task']
        row=pool[task]
        check(row['group']==r['group'] and x['split']=='train' and r['split']=='train','split')
        score=read(a/'official.json')
        t=read(a/'pair-transport.json')
        old=x['parent']
        check(score['id']==task and score['score']==old['score'] and t['ok'] and
              not t.get('unsettled') and old['physical']==old['tokens']==t['tokens'],'control')
        ev=lines(next((a/'kz').glob('*.jsonl')))
        decisions=[i for i,e in enumerate(ev) if e['event']=='train_decision']
        check(len(decisions)==1 and ev[decisions[0]]['action']=='native' and
              any(e['event']=='outcome' and e['evidence'].get('complete') and
              e['evidence'].get('executed') for e in ev[decisions[0]+1:]),'invalid native arm')
        check(old['versions'] and all(v['requested']==v['returned']==gate.MODEL and
              v['endpoint']==gate.ENDPOINT for v in old['versions']),'control identity')
        groups.add(r['group'])
        yield r,a,p,x,row
        if len(groups)==4:return

def prepare():
    check((ROOT==FIRST or PATCH) and not held(),'wrong root or hold')
    old=read(PARENT/'campaign.json')
    status=read(PARENT/'progress.json')
    check(digest(old)==CAMPAIGN and not status['active'] and not status['waiting'] and
          status['status'] in ('complete','needs_inspection'),'prior experiment')
    check((gate.PEER,gate.ENDPOINT,gate.MODEL)==tuple(LIMITS[k] for k in ('peer','endpoint','model'))
          and all(old[k]==v for k,v in LIMITS.items()),'changed settings')
    check(SOURCE==read('r7-build.json')['source'] and digest(read('generation-2.json'))==GEN,'source')
    cases=[]
    for r,a,p,x,row in controls():
        for action in ('deepen','contrast'):
            # The entire option is registered before the first new response.
            rules=[dict(domain=r['domain'],when=dict(memory='none',rival='ready',progress='unknown'),
                        action=action,preference={})]
            model=dict(at='opening',domain=r['domain'],rules=rules)
            origin=dict(experiment=x['experiment'],prefix_sha256=p['sha'],state_sha256=p['state_sha'])
            program=dict(mode='train',state=r['state'],context=r['context'],expected=action,
                         generation=GEN,rules=[],origin=origin,review=False,reviewKinds=[],
                         reviewPolicy=digest(model),r7=model)
            cases.append(dict(task=r['task'],domain=r['domain'],row=row,path=str(a.parent.parent),
                 prefix=p,action=action,policy={**NATIVE,r['state']:action,'r6':program},
                 review=False,source='fresh',status='pending',physical=0,requested=0,
                 environment=x['parent']['environment'],control_arm='parent',
                 native={k:x['parent'][k] for k in ('score','tokens','versions')}))
    check(len(cases)==8 and len(set(map(key,cases)))==8,'incomplete pilot')
    if PATCH:cases=repair_cases(cases)
    plan=dict(cases=cases)
    freeze('plan-g2.json',plan)
    return cases,dict(name='R7.1-repair' if PATCH else 'R7-context-contrast',source=SOURCE,inputs=digest(train.inputs()),
                      plan=digest(plan),prior=CAMPAIGN,**LIMITS)

def checked(cases):
    for c in cases:
        s=read(ROOT/'preflight'/key(c)/'result.json')
        check(verified(c) and s['r7']['action']==c['action'] and
              s['r7']['features']==c['policy']['r6']['r7']['rules'][0]['when'] and
              s['r7']['observations'] and s['r7']['rival'],'unsupported decision')

def run(cases,cfg):
    ready=read('checked.json')
    check(ready['experiment']==digest(cfg) and ready['signature']==signature(),'preflight drift')
    checked(cases)
    check(not held() and not Path('runs').exists() and not Path('campaign.json').exists(),'already started')
    route=gate.verify()
    check(route['peer']==cfg['peer'] and not route['fallback'],'route')
    save('ingress-start.json',route)
    freeze('campaign.json',cfg)
    Path('runs').mkdir()
    gate.SLOTS=Admission(4,occupied)
    engine.setup()
    active={}
    waiting=list(cases)
    finished=[]
    tag=digest(cfg)
    def state(status):
        save('progress.json',dict(status=status,experiment=tag,time=time.time(),
             active=list(active.values()),waiting=[[c['task'],c['action']] for c in waiting],
             finished=len(finished),summary=summarize(finished)))
    with ThreadPoolExecutor(max_workers=8) as pool:
        while active or waiting:
            for c in waiting.copy():
                if held():break
                if PATCH and (occupied()>=4 or not (FIRST/'runs'/key(c)/'outcome.json').is_file()):
                    continue
                check(digest(train.inputs())==cfg['inputs'],'drift')
                waiting.remove(c)
                active[pool.submit(execute,c,tag)]=[c['task'],c['action']]
            state('running')
            if not active:
                if held():return state('held')
                time.sleep(8)
                continue
            done,_=wait(active,timeout=6,return_when=FIRST_COMPLETED)
            for f in done:
                active.pop(f)
                z=f.result()
                finished.append(audit(z,ROOT/'runs'/key(z)/'child/audit'))
                save('results.json',dict(rows=finished,summary=summarize(finished)))
    pairs=[r['pair'] for r in finished if r.get('pair')]
    # Avoid selection on adherence. Withdraw only the option whose assigned
    # coverage is incomplete. Preserve every arm in the assignment report.
    incomplete={r['action'] for r in finished if not r.get('pair')}
    covered=[p for p in pairs if p['candidate']['action'] not in incomplete]
    model=fit(covered)
    model['withheld_options']=sorted(incomplete)
    if held() or PATCH:
        model.update(rules=[],withheld='hold or isolated repair cohort')
    freeze('next-policy.json',dict(parent=tag,model=model,policy=digest(model['rules']),
        next=dict(domain='swegym',at='opening',rules=model['rules']),leave_group_out=replay(covered)))
    state('complete' if len(pairs)==len(cases) else 'needs_inspection')

def main(mode):
    cases,cfg=prepare()
    print('REGISTER',[(c['task'],c['action']) for c in cases],flush=True)
    if mode=='check':
        check(not Path('campaign.json').exists(),'started')
        passed=offline(cases)
        check(len(passed)==len(cases),'resolve offline failures')
        checked(cases)
        save('checked.json',dict(experiment=digest(cfg),signature=signature(),paid=0,route=gate.verify()))
        print('VERIFIED',digest(cfg),flush=True)
    elif mode=='start':
        run(cases,cfg)
    else:raise ValueError('check or start')

if __name__=='__main__':
    os.umask(0o077)
    with open('controller.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try: main(sys.argv[1])
        except Exception:
            traceback.print_exc()
            raise
