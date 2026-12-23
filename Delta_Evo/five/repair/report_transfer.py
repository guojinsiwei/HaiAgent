"""Read-only joint view of the original runs and verified replacements."""
from collections import Counter,defaultdict
from pathlib import Path
import json,time,sys,os
from engine import check,digest,read
from observe11 import meter,workflow,events,FIELDS
from stage_bridge import NEW,OLD

def report():
    plan=read(NEW/'experiment.json')
    p=read(NEW/'progress.json')
    check(p['paired_plan']==digest(plan),'plan drift')
    out={'status':p['status'],'heartbeat_s':round(time.time()-p['time']),
         'pid_alive':(Path('/proc')/str(p['pid'])).is_dir(),
         'old_errors_superseded':len(plan['replacements']),
         'queued':len(p['waiting']),'live_api_new':p['live_api'],
         'active':[],'errors':[],'scores':{},'per_suite':{},'comparisons':{}}
    stats=defaultdict(Counter);versions=defaultdict(Counter)
    for c in list(plan['legacy'].values())+plan['queue']:
        k,t,b,arm=c['job'],c['row']['id'],c['row']['benchmark'],c['label']
        d=(OLD if k in plan['legacy'] else NEW)/'runs'/k
        a=d/'parent/audit'
        h=out['per_suite'].setdefault(b,{}).setdefault(arm,Counter())
        h['total']+=1
        if not (d/'assignment.json').is_file():
            h['waiting']+=1
            continue
        check(read(d/'assignment.json')==c,'assignment changed')
        s=Counter()
        meter(a,s,versions[arm])
        if arm!='native':workflow(a,s)
        if (a/'pair-identity.json').exists():
            pin=read(a/'pair-identity.json')
            source=plan['plugins'][arm]['source'] if arm in plan['plugins'] else read(NEW/'binding.json')[
                    'baseline' if arm=='native' else 'candidate']
            check(pin['source']==source and pin['policy']==c['policy'] and
                  pin['experiment']==c['experiment'] and pin['route']['model']==plan['model'],'binding')
            if arm in plan['plugins']:
                check(pin['transferModel']==plan['plugins'][arm]['model'],'model drift')
                for f in (a/'kz').glob('*.jsonl'):
                    for e in events(f):
                        if e['event']=='transfer_decision':
                            check(e['model']==pin['transferModel'],'decision drift')
                            s['selector_calls']+=1
                            s['selector_match']+=int(e['reason']=='match')
        stats[arm].update(s)
        if not (d/'outcome.json').exists():
            h['active']+=1
            log=a/'provider-events.jsonl'
            out['active'].append(dict(job=k,task=t,label=arm,requests=s['requests'],returned=s['returned'],
                tokens=s['tokens'],age=round(time.time()-log.stat().st_mtime) if log.exists() else None,
                checks=s['selector_calls'],applied=s['evo_committed']))
            continue
        z=read(d/'outcome.json')
        check(z['job']==k and z['experiment']==c['experiment'] and z['task']==t,'outcome drift')
        if z['status']!='scored':
            h['error']+=1
            out['errors'].append(z)
            continue
        grade=read(a/'official.json'); bill=read(a/'pair-transport.json')
        check(grade['id']==t and grade['score']==z['score'] in (0,1) and bill['ok'] and not bill['unsettled']
             and bill['tokens']==s['tokens']==read(d/'parent/result.json')['tokens'],'grade or ledger')
        h['scored']+=1;h['passed']+=z['score']
        rec=out['scores'].setdefault(t,{})
        check(arm not in rec and all(v[2]==z['environment'] for v in rec.values()),'comparison mismatch')
        rec[arm]=[z['score'],s['tokens'],z['environment']]
    for key,arms in [('original_5',('native','r11')),('transfer_4',('native','r11','semantic','r12'))]:
        paired=[v for v in out['scores'].values() if all(a in v for a in arms)]
        common=[v for v in paired if all(v[a][0] for a in arms)]
        out['comparisons'][key]=dict(pairs=len(paired),common=len(common),
            totals={a:dict(passed=sum(v[a][0] for v in paired),tokens=sum(v[a][1] for v in paired),
                common_tokens=sum(v[a][1] for v in common)) for a in arms})
    out['telemetry']={a:dict(s,versions=[dict(zip(FIELDS,v),requests=n) for v,n in versions[a].items()])
                      for a,s in stats.items()}
    return out

if __name__=='__main__':
    v=report()
    if '--all' not in sys.argv:v.pop('scores')
    print(json.dumps(v,ensure_ascii=False))
