"""Construct read-only post-plan tapes. No judge output or post-fork reasoning reaches any job."""
import json,os,hashlib,subprocess
from pathlib import Path
from collections import Counter
from engine import ROOT,read,save,lines,digest,check,prefix_info,gate
import pool8,train
from audit82 import session
from run61 import freeze
TOOLS={'read','glob','grep','kz_update','kz_history'}
def sha(s):return hashlib.sha256(s.encode()).hexdigest()
def compact(o):return json.dumps(o,ensure_ascii=False,separators=(',',':'),allow_nan=False)
def receipt(e):
    return dict(id=e['id'],tool=e['tool'],callId=e['callId'],key=e['key'],
                command=sha(e['command']),stdout=sha(e['stdout']),stderr=sha(e['stderr']),
                complete=e['complete'],error=e['nativeToolError'])
def point(row,path):
    a=path/'parent/audit'
    tp=read(a/'tape.json');n=tp['logical_count']
    task=row['id'];scope=tp['state']['scope']
    check(tp['task']==task and tp['arm']=='parent' and tp['state']['revision']==1,'source')
    check(read(path/'parent/job.json')['policy'][tp['state']['decision_state']]=='native','not_native')
    check(read(a/'pair-transport.json')['ok'],'transport')
    l=lines(next((a/'kz').glob('*.jsonl')))
    starts=[j for j,e in enumerate(l) if e['event']=='request_admitted']
    solver=iter(x['data']['message'] for x in session(a) if x['type']=='assistant/message')
    steps=[];obs=[];seen=set();choices=[]
    for i,j in enumerate(starts[:n+17]):
        role=l[j]['role']
        if role=='solver':blocks=next(solver)['content']
        if i<n:
            check(role==tp['tape'][i]['role'],'first_roles')
            continue
        if i+1>=len(starts) or role not in ('solver','monitor'):break
        batch=l[j:starts[i+1]]
        if role=='monitor':
            replies=[e for e in batch if e['event']=='role_response' and e['role']==role]
            if len(replies)!=1:break
            blocks=[dict(type='text',text=replies[0]['output'])]
        if not all(x['type'] in ('reasoning','text','tool-call') for x in blocks):break
        calls=[x for x in blocks if x['type']=='tool-call']
        if role=='solver' and (len(calls)!=1 or calls[0]['name'] not in TOOLS):break
        if any(e['event'] in ('semantic_planner_started','background_job_evidence','tool_rejected','checkpoint_restored') for e in batch):break
        admitted=[e for e in batch if e['event']=='tool_admitted']
        if len(admitted)!=len(calls) or any(e['name']!=c['name'] or e['callId']!=c['id'] for c,e in zip(calls,admitted)):break
        results=[e['evidence'] for e in batch if e['event']=='outcome' and e.get('evidence')]
        native=[c for c in calls if c['name'] in ('read','grep','glob')]
        if len(native)!=len(results):break
        if any(e['before']!=scope or e['after']!=scope or not e['executed'] or e.get('jobStage') or
               e.get('semanticRoute')!=tp['state']['active'] or e['callId']!=c['id'] for e,c in zip(results,native)):break
        steps.append(dict(role=role,number=i+1,model=gate.MODEL,blocks=blocks))
        obs+=results
        if len(obs)<3 or not results or l[starts[i+1]]['role']!='solver':continue
        if len(obs)>10:break
        # Selection uses *only* the already visible portion of a trajectory.
        misses=any(e.get('noMatch') or e.get('failureObserved') or e.get('nativeToolError') for e in obs[-4:])
        repeat=any(e.get('repeatedObservationOf') or (e.get('identicalReceipt') or {}).get('count',0)>1 for e in obs[-4:])
        repeated=len({e['key'] for e in obs})<len(obs)
        flag='repeat' if repeat or repeated else 'miss' if misses else 'inspection'
        if flag=='inspection' and len(obs)<4:continue
        choices.append(((flag=='inspection',abs(len(obs)-6),len(steps)),list(steps),list(obs),flag))
    if not choices:raise ValueError('no_read_window')
    _,steps,obs,flag=min(choices,key=lambda z:z[0])
    last=steps[-1]['number']
    ev=lines(a/'provider-events.jsonl')
    req=[e for e in ev if e['event']=='request' and e['logical_request']<=last]
    by={(e.get('lease'),e['event']):e for e in ev}
    check(len(req)==last and [e['logical_request'] for e in req]==list(range(1,last+1)),'retry_prefix')
    roles=tp['tape']+steps;leases=set();total=out=0
    for j,e in enumerate(req):
        lease=e['lease'];leases.add(lease)
        ident=by[lease,'llm_identity']; settlement=by[lease,'settlement_accepted']
        check((lease,'release') in by and e['role']==roles[j]['role'] and e['peer']==gate.PEER
              and e['endpoint']==gate.ENDPOINT and e['requested_model']==ident['returned_model']==gate.MODEL,
              'provider')
        check(e['experiment']==tp['experiment'] and e['task']==task,'request')
        total+=settlement['tokens'];out+=settlement['usage']['output_tokens']
        if j>=n:steps[j-n]['usage']=settlement['usage']
    # The frozen interval ends immediately before the next request, exclusive.
    from datetime import datetime
    end=datetime.fromisoformat(l[starts[last]]['time']).timestamp()
    waits=lines(a/'admission.jsonl') if (a/'admission.jsonl').exists() else []
    seconds=end-tp['started_ms']/1000-sum(e['wait_s'] for e in waits if e['lease'] in leases)
    check(0<seconds<7200 and 3*total+12*out<50000000,'prefix_time')
    p=prefix_info(a)
    p.update(tokens=total,requests=last,spent=3*total+12*out,seconds=seconds)
    # Retain only the text required to restore file ordering in complete search results.
    before=[e['evidence'] for e in l[:starts[n]] if e['event']=='outcome' and e.get('evidence')]
    order={e['callId']:e['stdout'] for e in before+obs if e['tool'] in ('grep','glob') and
           e['complete'] and not e['nativeToolError'] and not e.get('stderr')}
    body=compact(dict(rows=steps,observations=[receipt(e) for e in obs],order=order))
    root=ROOT/'bound-points'/digest(task)[:20]
    f=root/'parent/audit/tape.json'
    f.parent.mkdir(parents=True,exist_ok=True)
    if not f.exists():f.write_text(compact(dict(tp,tail9=body)))
    check(read(f)==dict(tp,tail9=body),'copy')
    env=read(path/'parent/result.json')['environment']
    return dict(path=str(root),prefix=p,environment=env,row=row,experiment=tp['experiment'],origin=str(path),
                tail=dict(sha=sha(body),anchor=obs[-1]['id'],at=last,signal=flag,scope=scope,actions=len(obs)))
def collect():
    os.umask(0o077)
    check(not Path('campaign.json').exists(),'started')
    available=train.available(train.pool()); index={r['id']:r for r in available}
    data=[(index[x['task']],ROOT.parent/x['path']) for x in read('history-r6.json')['rows']
          if x['domain']=='swegym' and x['task'] in index and x['task'] not in pool8.REFUSED
          and x['parent']['policy'][x['state']]=='native']
    paths,_,_=pool8.validation_sources(ROOT.parent,available)
    data.extend((index[k],p) for k,p in paths.items() if index[k]['benchmark']=='swegym')
    pts=[];ex=Counter()
    for row,path in data:
        try:pts.append(point(row,path))
        except (KeyError,ValueError,StopIteration,FileNotFoundError) as e:ex[type(e).__name__,str(e)[:45]]+=1
    print('EXCLUDED',ex)
    check(pts,'empty')
    ctx=json.loads(subprocess.check_output([str(ROOT/'assets/node/bin/node'),'extract.mjs'],
              input=json.dumps([x['path']+'/parent/audit/tape.json' for x in pts]).encode()))
    for x,c in zip(pts,ctx,strict=True):x['context']=c
    for s in ('train','validation'):
        rows=[p for p in pts if p['row']['split']==s]
        print(s,len(rows),len({p['row']['group'] for p in rows}),Counter(p['tail']['signal'] for p in rows))
    freeze('bound9.json',pts)
if __name__=='__main__':collect()
