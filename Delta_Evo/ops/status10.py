"""Read-only report. Run from the deployment root using venv/bin/python -B ops/status10.py."""
import json
from pathlib import Path
from collections import Counter,defaultdict

def read(p):
    return json.loads(Path(p).read_bytes())
def stream(p):
    if p and p.exists():
        with p.open() as f:
            for line in f:
                if line.endswith('\n'):yield json.loads(line)

def identity(a,tag):
    calls={};ids={};settled=set()
    for e in stream(a/'provider-events.jsonl'):
        if e['event']=='request':calls[e['lease']]=e
        if e['event']=='llm_identity':ids[e['lease']]=e
        if e['event']=='settlement_accepted':settled.add(e['lease'])
    for k,c in calls.items():
        x=ids.get(k,{})
        t=(tag,c['endpoint'],c['peer'],c['requested_model'],x.get('returned_model'),
           x.get('model_snapshot'),x.get('model_version'),x.get('system_fingerprint'))
        if k in ids:versions[t]+=1
        metering['requests']+=1
        metering['settled']+=int(k in settled)
        metering['settled_without_id']+=int(k in settled and k not in ids)
        metering['id_missing_returned']+=int(k in ids and not x.get('returned_model'))
    return len(calls),len(settled)

def state(a):
    out=Counter();actions=[];current=None;commit=None
    for e in stream(next((a/'kz').glob('*.jsonl'),None)):
        k=e['event']
        if k=='evo_committed':
            commit=e.get('commitSeq')
            current=dict(old=e['from'],to=e['to'],anchor=e['anchor'],tools=[],length=e['length'])
            actions.append(current)
            out['switched']+=int(e['to']!=e['from'])
        elif k=='evo_window_end' or (k=='semantic_planner_started' and e.get('commitSeq')!=commit):current=None
        if k in ('evo_started','evo_committed','evo_skipped','evo_window_end'):out[k]+=1
        if k=='outcome' and (r:=e.get('evidence')) and r.get('executed') and not r['callId'].startswith(('kz-critic-','kz-rollback-')):
            out['tools']+=1
            if current and current['to']==r.get('semanticRoute'):
                if not current['tools']:out['followed']+=1
                current['tools'].append(r['tool'])
    return out,actions

versions=Counter();metering=Counter()
for a in Path('generation').glob('proposal-*'):identity(a,'design')
p=read('progress.json')
print(p['phase'],p['status'],'active',len(p['active']),'waiting',len(p['waiting']))
totals=defaultdict(Counter)
effective={}
replaced={}
for phase in ('g1','g2'):
    replacement=Path(phase+'-retry1-cases.json')
    if not replacement.exists():continue
    record=read(phase+'-retry1-started.json')['receipt']
    effective[phase]={c['job'] for c in read(replacement)}
    replaced[phase]=set(record['attempts'])
    assert effective[phase]==set(record['retained'])|{v['job'] for v in record['attempts'].values()}
    assert len(effective[phase])==20
archived=Counter()
for f in sorted(Path('runs').glob('*/assignment.json')):
    c=read(f);d=f.parent;a=d/'parent/audit';arm=c['label'];phase=c['phase'];key=(phase,arm)
    if phase in effective and c['job'] not in effective[phase]:
        assert c['job'] in replaced[phase] and read(d/'outcome.json')['status']=='error'
        archived[read(d/'outcome.json')['reason']]+=1
        identity(a,'archived/'+arm)
        continue
    n,m=identity(a,arm);stats,actions=state(a)
    totals[key].update(stats)
    if (d/'outcome.json').exists():
        z=read(d/'outcome.json')
        totals[key][z['status']]+=1
        if z['status']=='scored':totals[key]['passed']+=z['score']
        else:print('ERROR',c['row']['id'],arm,z['reason'])
    else:print(c['row']['task'],arm,n,m,'tools',stats['tools'],'actions',actions)
if archived:print('ARCHIVED (excluded from scores, included in metering)',dict(archived))
for k,v in sorted(totals.items()):print(k,dict(v))
print('metering',dict(metering))
for k,v in versions.items():print('version',k,v)
for f in sorted(Path('.').glob('g?-feedback.json')):print('SELECTION',f,read(f)['selection'])
for f in ('HOLD','controller-error10.json','evaluation10-results.json'):
    if Path(f).exists():print('FOUND',f)
