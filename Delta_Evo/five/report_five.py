"""Read-only status. From core run PYTHONPATH=.:ops:finish:.. venv/bin/python -B ../report_five.py"""
from collections import Counter,defaultdict
from pathlib import Path
import sys,time,json
from observe11 import events,meter,workflow,FIELDS
from five import read,check,DOM,B,ROOT,MODEL,digest,ex,ARMS

def status():
    p=read('progress.json')
    out={'active':len(p['active']),'waiting':len(p['waiting']),'last_update_s':round(time.time()-p['time']),
         'staged':[], 'held':Path('HOLD').exists(), 'errors':p['errors'],'scores':{},'per_suite':{},
         'model':MODEL, 'paused':p['paused']}
    stats={k:Counter() for k in ARMS}
    versions={k:Counter() for k in ARMS}
    for b in DOM:
        f=Path('plans/'+b+'.json')
        if not f.is_file() or not Path('plans/'+b+'.ready').is_file():continue
        plan=read(f);cfg=plan['cfg']
        check(cfg['binding']==B and plan['jobs']==ex.cases(cfg,'validation',ARMS) and
              plan['pin']==digest([cfg,plan['jobs']]),'plan drift')
        out['staged'].append(b)
        bench=out['per_suite'][b]={k:Counter() for k in ARMS}
        for c in plan['jobs']:
            k=c['label'];d=ROOT/'runs'/c['job'];a=d/'parent/audit'
            if not d.is_dir():continue
            check(read(d/'assignment.json')==c,'assigned wrong job')
            bench[k]['started']+=1
            if (a/'pair-identity.json').exists():
                r=read(a/'pair-identity.json')
                check((r['source'],r['experiment'],r['policy'],r['workerId'])==(
                    B['baseline' if k=='native' else 'candidate'],c['experiment'],c['policy'],B['worker']),'source')
            s=stats[k]
            meter(a,s,versions[k]);workflow(a,s)
            if not (d/'outcome.json').exists():continue
            z=ex.verify(c,read(d/'outcome.json'))
            if z['status']!='scored':
                bench[k]['error']+=1
                continue
            board=read(a/'pair-transport.json')
            check(board['ok'] and not board['unsettled'] and board['tokens']==read(d/'parent/result.json')['tokens'],'meter')
            bench[k]['scored']+=1
            bench[k]['passed']+=z['score']
            out['scores'].setdefault(z['task'],{})[k]=[z['score'],board['tokens'],z['environment']]
    paired=[v for v in out['scores'].values() if len(v)==2]
    check(all(v['native'][2]==v['r11'][2] for v in paired),'unmatched environments')
    out['pairs']=len(paired);out['common']=sum(all(r[0] for r in v.values()) for v in paired)
    for k in ARMS:
        stats[k].update(paired_pass=sum(v[k][0] for v in paired),paired_tokens=sum(v[k][1] for v in paired),
            common_tokens=sum(v[k][1] for v in paired if all(r[0] for r in v.values())))
        stats[k]=dict(stats[k],versions=[dict(zip(FIELDS,v),requests=n) for v,n in versions[k].items()])
    out['telemetry']=stats
    return out
if __name__=='__main__':
    result=status()
    if '--all' not in sys.argv:result.pop('scores')
    print(json.dumps(result))
