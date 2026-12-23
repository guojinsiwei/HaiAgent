"""Read-only, pairwise scoring and verification of the study currently on surf3."""
from pathlib import Path
import json,sys,time
from collections import Counter
from observe11 import snapshot,events,workflow
from engine import ROOT,read,check,digest,make,save
import experiment10 as ex

def report():
    check(ROOT.name=='delta-evo-r11-16-20261217' and ROOT==Path.cwd(),'study')
    cfg=read('campaign.json')
    started=read('started16.json')
    fixed=read('evolved11.json')
    tasks=read('validation-cases.json')
    check(started['pin']['config']==digest(cfg) and started['pin']['cases']==digest(tasks)
          and digest(fixed)==cfg['evolution'] and ex.signature()==cfg['source']
          and tasks==ex.cases(cfg,'validation',dict(native=None,r11=fixed['candidates'][0])),'drift')
    s=snapshot()
    for label in ['native','r11']:
        check(all(v['requested']==cfg['model'] and v['returned'] in (None,cfg['model'])
              and v['peer']==cfg['peer'] and v['endpoint_host']=='api-cn.relaycore.cn'
              for v in s[label]['versions']),'model or ingress changed')
    live=[];done={};errors=[]
    for c in tasks:
        d=ROOT/'runs'/c['job'];a=d/'parent/audit'
        if not (d/'parent/job.json').exists():continue
        j=read(d/'parent/job.json')
        check(j==make(c['row'],'parent',c['experiment'],c['policy']) and
              all(j['prefix_'+k]==0 for k in ['requests','seconds','tokens','spent']),'job drift')
        bound=(a/'pair-identity.json').exists()
        if bound:
            pin=read(a/'pair-identity.json')
            check(all(pin[k]==j[k] for k in ['policyId','task','source','experiment']),'wrong arm')
        if (d/'outcome.json').exists():
            z=ex.verify(c,read(d/'outcome.json'))
            if z['status']=='scored':
                done.setdefault(z['task'],{})[c['label']]=(z['score'],read(d/'parent/result.json')['tokens'])
            else:errors.append([z['task'],c['label'],z['reason']])
            continue
        ev=a/'provider-events.jsonl'
        counts=Counter(row['event'] for row in events(ev))
        workflow(a,counts)
        live.append(dict(task=j['task'],arm=c['label'],bound=bound,requests=counts['request'],
                         released=counts['release'],tools=counts['tools'],
                         last_event_s=round(time.time()-ev.stat().st_mtime) if ev.exists() else None))
    paired={t:v for t,v in done.items() if len(v)==2}
    summary={}
    for k in ['native','r11']:
        summary[k]=dict(passed=sum(row[k][0] for row in paired.values()),
                        won=sum(row[k][0]==1 and sum(x[0] for x in row.values())==1 for row in paired.values()),
                        tokens=sum(row[k][1] for row in paired.values()),
                        common_tokens=sum(row[k][1] for row in paired.values() if all(x[0] for x in row.values())))
    return dict(time=time.time(),pin=started['pin'],telemetry=s,running=live,errors=errors,
                scores=done,matched=len(paired),paired=summary)

if __name__=='__main__':
    data=report()
    if sys.argv[1:]==['record']:save('logs/verified16.json',data)
    s=data['telemetry']
    print('active',len(data['running']),'waiting',s['waiting'],'blocked',s['blocked'],'errors',data['errors'])
    print('matched',data['matched'],data['paired'])
    for k in ['native','r11']:
        print(k,{n:v for n,v in s[k].items() if v and n!='versions'},[v for v in s[k]['versions'] if v['returned']])
    for row in data['running']:print(row)
