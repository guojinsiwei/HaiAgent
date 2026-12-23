"""One independent replacement for the unscored native AppWorld opening."""
import os,fcntl,time,sys
from engine import ROOT,read,save,lines,digest,check,make,gate
from design10 import locked,hashfiles
from scan11 import PREV
import experiment10 as ex
import transport_g2
from boot10 import setup,route

FAILED='54f0b33a8df90edb2f1f'

def verify():
    cfg=read('campaign.json')
    check(ROOT.name=='delta-evo-r11-20261217' and ROOT==ROOT.cwd() and
          digest(cfg)=='47a91d609d850b0f12e01d6f4989daed4963c878f0a512d3650d0989bb17f716'
          and cfg['source']==ex.signature() and not ex.blocked(),'configuration or hold')
    program,=read('evolved11.json')['candidates']
    cases=read('validation-cases.json')
    check(cases==ex.cases(cfg,'validation',dict(native=None,r11=program)),'changed manifest')
    c,=[x for x in cases if x['job']==FAILED]
    d=ROOT/'runs'/FAILED
    a=d/'parent/audit'
    original=ex.verify(c,read(d/'outcome.json'))
    check(c['row']['id']=='appworld:d0b1f43_2' and c['label']=='native' and
          original['status']=='error' and original['reason']==read(a/'provider-stop.json')['reason']
          =='gpt_response_id_changed' and original['official_present'] is False and
          not (a/'official.json').exists() and not (d/'parent/result.json').exists(),'graded or different failure')
    ev=lines(a/'provider-events.jsonl')
    host=lines(a/'host-ledger.jsonl')
    req=[z['lease'] for z in ev if z['event']=='request']
    resp=[z for z in ev if z['event']=='response']
    paid=[z for z in host if z['event']=='settled']
    acc=[z for z in ev if z['event']=='settlement_accepted']
    check(len(set(req))==len(req)==2 and not any(z['event']=='release' for z in ev) and
          not any(z['event']=='reconciliation_required' for z in host) and
          all([z['lease'] for z in arr]==req for arr in (resp,paid,acc)) and
          all(z['binding_failure']=='extra_item' and z['complete'] is False for z in resp) and
          [z['usage'] for z in paid]==[z['usage'] for z in acc] and
          not any(z['event']=='outcome' for f in (a/'kz').glob('*.jsonl') for z in lines(f)),
          'unsettled, different error or tool delivered')
    pins=[d/'outcome.json',a/'host-ledger.jsonl',a/'provider-events.jsonl',ROOT/'ops/repair11.py']
    exp=digest([c['experiment'],'clean-replace-1',digest(original)])
    fresh=dict(c,experiment=exp,job=exp[:20])
    check(make(c['row'],'parent',exp,c['policy'])==dict(read(d/'parent/job.json'),
          experiment=exp,id=digest([exp,c['row']['id'],'parent'])) and
          not os.path.lexists(ROOT/'runs'/fresh['job']),'retry drift or duplicate')
    return dict(replaces=FAILED,case=fresh,proof=hashfiles(pins),prior_spend_micro_cny=paid[-1]['spent'])

def run():
    manifest=read('repair11-plan.json')
    check(verify()==manifest,'repair changed')
    print('QUEUED',manifest['case']['job'],flush=True)
    # Both original controllers have finished before the replacement can post.
    with open('controller11.lock','a') as new, (PREV/'controller10.lock').open('r') as old:
        for fd in (new,old):fcntl.flock(fd,fcntl.LOCK_EX)
        for root in (ROOT,PREV):
            p=read(root/'progress.json')
            check(p['phase']=='validation' and not (p['active'] or p['waiting']) and
                  p['status'] in ('complete','needs_inspection') and
                  not any((root/k).exists() for k in ('STOP','USER-STOP','HOLD')),'hold or unfinished')
        check(verify()==manifest,'source drift')
        rows=read('validation-results.json')
        check(len(rows)==8 and ex.report(rows,['native','r11'],'validation')['missing']>=1,'unexpected scores')
        setup()
        transport_g2.install()
        locked('repair11-started.json',dict(time=time.time(),route=route(),plan=digest(manifest)))
        check(not ex.blocked(),'operator stop')
        case=manifest['case']
        result=ex.run_one(case)
        item,=[r for r in rows if r['task']==result['task']]
        check(item['cases']['native']['job']==FAILED,'different pairing')
        item['cases']['native']=result
        report=ex.report(rows,['native','r11'],'validation')
        locked('repair11-result.json',dict(outcome=result,summary=report))
        print('REPAIRED',result['status'],report,flush=True)

if __name__=='__main__':
    os.umask(0o077)
    with open('repair11.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if sys.argv[1:]==['check']:
            v=locked('repair11-plan.json',verify())
            print('CHECKED',v['replaces'],v['case']['job'],v['prior_spend_micro_cny'])
        elif sys.argv[1:]==['queue']:run()
        else:raise SystemExit(2)
