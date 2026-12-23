"""Verify the R11 cohort and re-create only pre-action views, locally on the trajectory host."""
from collections import Counter, defaultdict
from pathlib import Path
import json,os,subprocess,sys,hashlib
HERE=Path(__file__).resolve().parent
BASE=HERE.parent
PREV=BASE/'delta-evo-r11-20261217'
INVENTORY='766915c03889694ca90c78f2127318f0345cf5a942d0f99bbf304fcd2f2163b4'
def check(test,msg):
    if not test:raise ValueError(msg)
def read(p):return json.loads(Path(p).read_bytes())
def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def save(p,data):
    p=Path(p)
    tmp=p.with_suffix('.partial')
    tmp.write_text(json.dumps(data,sort_keys=True,indent=2)+'\n')
    tmp.replace(p)
def trace_views(events,start,fork):
    # No final planner snapshot. Never use a newly proposed route for its own decision.
    route={};active=None;goal='';ready=set();obs=[];contexts=[];marks=[];bindings={}
    proposal=[];last_planned=None;last_action=None;replayed=0
    def capture(i,kind,action=None):
        prior=route.get(active,{'id':active})
        phase='opening' if kind in ('fork','opening') and not any(r.get('semanticRoute') for r in obs) else 'route'
        last=[r for r in obs if r.get('semanticRoute')==(None if phase=='opening' else active)][-7:]
        context=dict(goal=goal,route=prior,rows=last,rival=bool(ready-{active}),memory=False)
        contexts.append(context)
        marks.append(dict(at=i,n=len(obs),kind=kind,action=action,route=bool(prior.get('hypothesis')),phase=phase,window=len(last)))
    def define(v,key):
        return dict(id=key,**{k:v.get(k,'') for k in ('hypothesis','mechanism','target','progress_signal','abandon_when')})
    for i,e in enumerate(events):
        tag=e['event']
        if fork and fork['line']==i:
            capture(i,'fork',fork['action'])
        if tag=='role_request' and e.get('role')=='semantic_planner':
            info=e.get('payload') or {}
            if info.get('original_task'):goal=info['original_task']
            for r in info.get('routes',[]):
                if not isinstance(r,dict) or not r.get('id'):continue
                route[r['id']]=define(r,r['id'])
                if r.get('status')=='ready':ready.add(r['id'])
                else:ready.discard(r['id'])
            if active and i>=start and info.get('stage')=='route_review' and (info.get('trigger') or {}).get('kind')=='route_window':
                last_planned=len(marks);capture(i,'review')
                contexts[-1]['memory']=bool(info.get('memories'))
            proposal=[]
        elif tag=='role_response' and e.get('role')=='semantic_planner':
            try:
                val=e['output']
                if isinstance(val,str):val=json.loads(val.strip().strip(chr(96)+'~').removeprefix('json'))
                if not isinstance(val,dict):continue
                if isinstance(val.get('new_routes'),list):proposal=val['new_routes']
                elif 'hypothesis' in val and 'mechanism' in val:proposal=[val]
            except (KeyError,ValueError):continue
        elif tag in ('semantic_planner_unavailable','semantic_plan_failed'):
            last_planned=None
        elif tag in ('semantic_route_selected','semantic_route_switched'):
            prev=e.get('from')
            if last_planned is not None and prev and prev==active and (e.get('trigger') or {}).get('kind')=='route_window':
                # An association only: native planner stayed or changed direction.
                marks[last_planned]['action']='pivot' if e['to']!=prev else 'stay'
            last_planned=None
            ids=e.get('proposed_ids',[])
            if len(ids)==len(proposal):
                for k,r in zip(ids,proposal):
                    if isinstance(r,dict):route[k]=define(r,k)
            ready.update(ids)
            if prev and e['to']!=prev and (e.get('trigger') or {}).get('kind')=='route_window':ready.add(prev)
            active=e['to'];ready.discard(active);proposal=[]
            if i>=start and not prev and not fork and obs:capture(i,'opening')
        elif tag=='semantic_window_updated':
            ready.intersection_update(e['retained'])
            if marks and marks[-1]['at']==i-1 and marks[-1]['kind']=='opening':
                contexts[-1]['rival']=bool(ready-{active})
        elif tag=='semantic_route_action':
            bindings[e['callId']]=e['route_id']
        elif tag=='outcome':
            r=e.get('evidence') or {}
            if not r.get('executed') or r.get('jobStage') or str(r.get('callId')).startswith(('kz-rollback-','kz-critic-')):continue
            obs.append({k:(v[:4096] if isinstance(v,str) else v) for k,v in r.items() if k in {
                'id','tool','key','complete','executed','semanticRoute','before','after','nativeToolError','timedOut','aborted',
                'checkStatus','rawHashes','repeatedObservationOf','repeatedObservationCount','identicalReceipt','category',
                'noMatch','failureObserved','exitCode','stdout','stderr','clean','suspect','pipelineNonzero','reportedDiagnostic','command'}})
            link=bindings.pop(r.get('callId'),None)
            if link:
                check(r.get('semanticRoute',link)==link,'route identity')
                obs[-1]['semanticRoute']=link
            if i<start:replayed+=1
            elif active and obs[-1].get('semanticRoute')==active:capture(i,'view')
        elif tag=='evo_started' and i>=start:
            last_action=len(marks);capture(i,'workflow')
            contexts[-1]['memory']='memory' in e.get('signals',[])
        elif tag=='evo_committed' and last_action is not None:
            marks[last_action]['action']='pivot' if e.get('from')!=e.get('to') else 'stay'
            last_action=None
        elif tag=='evo_skipped':last_action=None
    return contexts,marks,replayed

def identity(audit,census):
    # Requests and usage remain bound to the original physical-call logs.
    names=defaultdict(dict)
    for line in (audit/'provider-events.jsonl').open():
        e=json.loads(line)
        if e.get('lease') and e['event'] in ('llm_identity','request'):
            names[e['lease']][e['event']]=e
    for call in names.values():
        q=call.get('request',{});m=call.get('llm_identity',{})
        census[(q.get('endpoint'),q.get('requested_model'),m.get('returned_model'),m.get('model_version'),
                m.get('model_snapshot'),m.get('system_fingerprint'),q.get('role'),bool(q.get('attempt')))]+=1

def main():
    from forks import identify
    sys.path.append(str(PREV/'ops'))
    from trajectory_features11 import _prefix
    os.umask(0o077)
    inv=read(PREV/'inventory11.json')
    check(digest(inv)==INVENTORY==read(PREV/'design11.json')['inventory'],'inventory lock')
    allowed={r['id']:r for r in read(PREV/'all.json')['tasks'] if r['split']=='train'}
    result=[];seen=set();census=Counter()
    with subprocess.Popen([str(HERE/'assets/node/bin/node'),str(HERE/'encode.mjs')],stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE,text=True) as proc:
        features=json.loads(proc.stdout.readline())
        for row in inv['rows']:
            path=BASE/row['path'];audit=path.parents[1]
            check(path==path.resolve() and path.is_relative_to(BASE/row['dataset']) and
                  row['sha'] not in seen and sha(path)==row['sha'],'changed journal')
            seen.add(row['sha'])
            check(allowed[row['task']]['group']==row['group'] and row['task'] not in inv['holdout'],'task leak')
            official=read(audit/'official.json')
            check(official['id']==row['task'] and official['score']==row['score'] in (0,1),'grade')
            identity(audit,census)
            status,start=_prefix(path,{'task':row['task'],'arm':row['arm']})
            check(status==('verified' if row['arm']=='child' else 'none'),'prefix')
            lines=path.read_bytes().splitlines()
            data=[json.loads(x) for x in lines if x.strip()]
            start=sum(bool(x.strip()) for x in lines[:start])
            fork=identify(row,audit,data)
            contexts,marks,replayed=trace_views(data,start,fork)
            proc.stdin.write(json.dumps(contexts,separators=(',',':'))+'\n');proc.stdin.flush()
            vectors=json.loads(proc.stdout.readline())
            for v,m in zip(vectors,marks,strict=True):m['x']=v
            check(sum(m['kind']=='fork' for m in marks)==int(fork is not None),'missing fork anchor')
            result.append(dict(task=digest(row['task']),group=digest(row['group']),domain=row['domain'],score=row['score'],
                               trajectory=row['sha'],fork=fork,replayed=replayed,points=marks))
            if len(result)%100==0:print('verified',len(result),flush=True)
        proc.stdin.close()
        check(proc.wait()==0,'feature extractor')
    check(len(result)==513 and len({r['task'] for r in result})==173,'incomplete')
    source={n:sha(HERE/n) for n in ('forks.py','features.mjs','encode.mjs','extract.py')}
    dataset=dict(source=source,inventory=INVENTORY,features=features,rows=result)
    save(HERE/'contexts.json',dataset)
    counts=Counter(m['kind'] for r in result for m in r['points'])
    versions=[dict(zip(('endpoint','requested','returned','version','snapshot','fingerprint','role','retry'),k),count=v)
              for k,v in census.items()]
    audit=dict(rows=len(result),tasks=len({r['task'] for r in result}),groups=len({r['group'] for r in result}),
        domains=Counter(r['domain'] for r in result),views=counts,versions=versions,
        without_views=sum(not r['points'] for r in result),known_route=sum(m['route'] for r in result for m in r['points']),
        skipped_prefix=sum(r['replayed'] for r in result),source=source,digest=digest(dataset),inventory=INVENTORY)
    save(HERE/'intake.json',audit)
    print({k:v for k,v in audit.items() if k not in ('source','versions')})
if __name__=='__main__':main()
