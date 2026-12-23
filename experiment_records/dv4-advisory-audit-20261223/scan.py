"""Read-only scanner executed by fetch.py via SSH, with paths injected."""
import pathlib,hashlib,collections,gzip,json,sys
P=pathlib.Path
def read(f):return json.loads(f.read_bytes())
def lines(f):
    if f.is_file():
        with f.open('rb') as src:
            for line in src:
                if line.strip():yield json.loads(line)
def digest(x):
    return hashlib.sha256((x if isinstance(x,str) else json.dumps(x,ensure_ascii=False,sort_keys=True)).encode()).hexdigest()[:32]
def inc(d,k): d[str(k)]=d.get(str(k),0)+1
def scan(b,j,a,t,s,old):
    base=P(b)/'runs'/j/'parent/audit'
    i=read(base/'pair-identity.json')
    assert i['source']==s and i['task']==t and i['arm']=='parent', (b,j,t,a,i['task'],i['arm'])
    r=dict(batch=b,job=j,arm=a,task=t,source=s,old=old,transport=str(i.get('transport'))[:130],
           provider={},roles={},endpoint={},model={},ident={},reasoning={},events={},denied={},gates={},tools={},state=[],ev=[],trace=[])
    for e in lines(base/'provider-events.jsonl'):
        ev=e['event'];inc(r['provider'],ev)
        if ev=='request':
            inc(r['roles'],e['role']);inc(r['endpoint'],e['endpoint']);inc(r['model'],e['requested_model'])
        if ev=='llm_identity':
            inc(r['ident'],[e.get(k) for k in ('returned_model','model_version','model_snapshot','system_fingerprint')])
    for e in lines(base/'route.jsonl'):
        if e.get('event')=='request_shape':inc(r['reasoning'],e.get('thinking'))
    idx={};step=0
    for e in lines(base/'dsh.jsonl'):
        if e.get('phase')=='step_start':step=e.get('step',step+1)
        if e.get('type')=='tool_call':
            t=e['tool'];inc(r['tools'],t)
            arg=e.get('input') or {}
            cmd=arg.get('command') if t=='bash' else t+' '+json.dumps(arg,ensure_ascii=False)
            assert e['callId'] not in idx
            idx[e['callId']]=len(r['ev'])
            r['ev'].append(dict(tool=t,step=step,c=digest(cmd)))
        if e.get('type')=='tool_result':
            cid=e.get('callId') or e.get('toolCallId') or e.get('id')
            if cid not in idx:
                inc(r.setdefault('unlinked',{}),','.join(e.keys()))
                continue
            o=str(e.get('result',''));q=r['ev'][idx[cid]]
            q.update(status=e.get('status'),o=digest(o),nonempty=o.strip() not in ('','(no output)'))
            if '"executed":false' in o[:140] or '"executed": false' in o[:140]:
                try:rec=json.loads(o[o.find('{'):])
                except Exception: rec={}
                q.update(blocked=rec.get('reason') or 'other',next=rec.get('advisoryNext'))
            if '"advisoryNext":true' in o.replace(' ','')[:3000]:q['next']=True
    files=sorted((base/'kz').glob('*.jsonl'));r['sessions']=len(files)
    for f in files:
        for n,e in enumerate(lines(f)):
            ev=e.get('event');inc(r['events'],ev)
            p=idx.get(e.get('callId'),-1)
            if ev=='gate':
                d=e['decision'];inc(r['gates'],d.get('reason'))
                if not d['allowed']:inc(r['denied'],d.get('reason'))
                r['trace'].append([n,'gate',p,d['allowed'],d.get('reason'),d.get('advisoryNext')])
            if ev=='semantic_route_switched':
                r['trace'].append([n,'switch',e['to'],e['revision'],e['trigger']['kind'],e.get('reason','')[:360],e.get('source')])
            if ev=='semantic_plan_accepted':r['trace'].append([n,'plan',e['active'],e['revision']])
            if ev=='semantic_route_action':r['trace'].append([n,'act',p,e['route_id']])
            if ev=='semantic_route_execution':r['trace'].append([n,'exec',e['revision'],e.get('repeat'),e.get('evidence_id'),e.get('kind')])
            if ev=='semantic_replan_queued':r['trace'].append([n,'queue',e.get('kind') or (e.get('trigger') or {}).get('kind')])
            if ev=='outcome':
                z=e.get('evidence') or {}
                if p>=0:r['ev'][p].update(key=digest(z.get('key')) if z.get('key') else None,executed=z.get('executed'))
        if f.with_suffix('.json').exists():
            state=read(f.with_suffix('.json'))['state']
            r['counters']=state['counters']
            r['guard']=i['guard']
            r['state'].append({k:v for k,v in state.items() if ('advis' in k.lower() or 'reject' in k.lower()) and isinstance(v,(bool,int))})
    r['guard']=i['guard']
    return r
jobs={row[1] for row in paths}
extra=[]
for b in ['dv4-five25-20261219/five','dv4-original-25-20261219/live']:
    for j in read(P(b)/'checked.json')['jobs']:
        if j['label']!='delta_v4' or j['job'] in jobs:continue
        ident=P(b)/'runs'/j['job']/'parent/audit/pair-identity.json'
        if ident.is_file():
            i=read(ident)
            assert i['source']==paths[0][4]
            extra.append([b,j['job'],'delta_v4',i['task'],i['source']])
with gzip.GzipFile(mode='wb',fileobj=sys.stdout.buffer) as out:
    for row in paths+extra:
        out.write(json.dumps(scan(*row,row in extra),ensure_ascii=False).encode()+b'\n')
