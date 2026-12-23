"""Test real first decisions separately. A diagnostic response never reaches DSH."""
import os,sys,time
from pinned import FIRST
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from pinned import B,RELAY,RELAY_ID,prepare,read,save,sha,serial,now,locks,require,ARMS
from preflight import gate,exercise,host
from official_route import PIN,ENDPOINT
from settings200 import CFG

V=B/'validation'
def first_calls(p):
    source=read(RELAY/'offline-check.json')
    require(source['verified']==RELAY_ID,'untrusted reference')
    proof=read(B/'offline-check.json')
    require(proof['verified']==p['id'] and proof['checks']==source['checks'] and not proof['paid'],'observations changed')
    items=[]
    for pt in p['points']:
        for a in ARMS:
            task=pt['task']
            d=V/pt['id']/a
            msg=gate.validation_inputs[task,a]
            require(msg['max_tokens']==16384 and msg['messages'] and msg['tools'],'not a native decision')
            old=RELAY/'runs'/pt['id']/'0'/a
            refs=[r for f in old.glob('attempt-*/physical.jsonl') for r in host.lines(f)
                  if r['role'] in gate.SOLVER and r['step']==0 and r['event']!='start' and r.get('stream')]
            t=p['temperature'][a]
            body=dict(**msg,model='deepseek-v4.1-flash-1214',temperature=t,stream=True,
                      stream_options={'include_usage':True},thinking={'type':'disabled'},reasoning_effort='none')
            matched=any(r['body_sha']==sha(serial(body))for r in refs)
            normalized=serial(body).replace(b'official-deepseek',b'relaycore-deepseek').replace(b'deepseek-flash',b'deepseek-v4.1-flash-1214')
            alias_match=any(r['body_sha']==sha(normalized)for r in refs)
            meta=dict(plan=p['id'],task=task,point=pt['id'],arm=a,trial=sha(serial([p['id'],'validation',pt['id'],a])),
                      phase='validation',benchmark='SWE-Verified',role='solver',logical=1,step=0,temperature=t,
                      initial_sha=sha(serial(msg)),reference_present=bool(refs),reference_body_match=matched,alias_match=alias_match)
            items.append((d,msg,meta))
    require(len(items)==len(gate.validation_inputs)==15,'missing arms')
    print('reference body hashes',sum(m['reference_body_match'] for _,_,m in items),
          '/',sum(m['reference_present']for _,_,m in items),'available; all 15 matched observations',flush=True)
    return items

def valid(r):
    route=r.get('route')or{}
    return (r['event']=='ok' and r.get('http')==200 and r.get('mode')=='sse' and r.get('done')
        and r.get('provider')=='DeepSeek' and r.get('endpoint')==ENDPOINT and r.get('requested')==CFG['model']
        and r.get('returned') in (CFG['model'],'deepseek-v4.1-flash-1214') and not r.get('reasoning_present')
        and r.get('finish_reason') in ('stop','tool_calls') and r.get('max_tokens')==16384
        and r.get('tokens') and not r['unknown'] and not r['output_stats']['mixed_scripts']
        and route.get('peer')==PIN and route.get('fallback') is False)

def audit_chain(rows,fix=False):
    sent=[r for r in rows if r.get('posted') and r['event']!='start']
    if not sent or not valid(sent[-1]):return False
    if fix:return len(sent)==1 and sent[0]['step']==1 and sent[0].get('recovery') and bool(sent[0].get('toolnames'))
    if sent[0]['step']!=0 or sent[0].get('recovery'):return False
    if len(sent)==1:return True
    first,last=sent
    return (first.get('error')=='invalid_tool_json' and first.get('tool_json_error') and first.get('done')
            and not first.get('reply_sha') and first.get('tokens') and first.get('http')==200
            and first.get('finish_reason')=='tool_calls' and not first['unknown'] and not first['output_stats']['mixed_scripts']
            and first['temperature']==last['temperature'] and first['arm']==last['arm'] and first['task']==last['task']
            and last['step']==1 and last['recovery'] and bool(last.get('toolnames')))

def replay(item,fix=False):
    d,msg,meta=item
    if gate.held():return None
    state=gate._state(520)
    audit=d/'audit'
    q=dict(**msg,number=1,role='solver')
    if fix:
        prev=host.lines(FIRST/'validation'/meta['point']/meta['arm']/'physical.jsonl')[-1]
        require(prev['uid']=='f4436ca4315e48cdaa628b5519849e26' and prev.get('http')==200
                and prev.get('done') and prev['finish_reason']=='tool_calls' and prev.get('tokens')==23373
                and prev['error'].startswith('Unterminated string') and prev['arm']=='high','unexpected prior event')
        audit=B/'correction'/'audit'
        state['decisions']=1
        state['seen'].add(1)
        q.update(number=10**12+1,messages=msg['messages']+[gate.next_hint('invalid_tool_json')],_cut_recovery=True)
        meta=dict(meta,phase='correction',trial=sha(serial([meta['trial'],prev['uid']])),
            prior_uid=prev['uid'],same_request=meta['initial_sha']==prev['initial_sha'])
        print('prior failure same request hash:',meta['same_request'],flush=True)
    audit.mkdir(parents=True,exist_ok=False)
    save(audit/'solver-start.json',dict(monotonic=time.monotonic(),at=now()))
    save(audit/'meta.json',meta)
    j=dict(id=meta['trial'],task=meta['task'],arm=meta['arm'],phase=meta['phase'],wall=520,experiment=meta['plan'])
    try:
        if fix:gate._respond_one(j,audit,False,state,q)
        else:gate._respond(j,audit,False,state,q)
    except Exception as ex:
        print('validation failed',meta['task'],meta['arm'],type(ex).__name__,flush=True)
        return None
    rows=host.lines(audit.parent/'physical.jsonl')
    r=rows[-1]
    print(now(),meta['phase'],meta['task'],meta['arm'],r.get('http'),r.get('finish_reason'),
          (r.get('usage') or {}).get('completion_tokens'),(r.get('output_stats')or{}).get('mixed_scripts'),
          r.get('toolnames'),'physical',state['count'],flush=True)
    if not audit_chain(rows,fix) or sum(x.get('tokens',0) for x in rows)!=state['tokens']:return None
    return r

def verify(p):
    proof=read(B/'validation.json')
    require(proof['plan']==p['id'] and proof['passed'] and not gate.held(),'validation did not pass')
    correction=B/'correction'/'physical.jsonl'
    require(proof['correction']==sha(correction.read_bytes()) and audit_chain(host.lines(correction),True),'correction not verified')
    count=Counter()
    for pt in p['points']:
        for a in ARMS:
            f=V/pt['id']/a/'physical.jsonl'
            rows=host.lines(f)
            r=rows[-1]
            require(proof['hashes'][str(f.relative_to(B))]==sha(f.read_bytes()) and valid(r)
                   and r['task']==pt['task'] and r['arm']==a and r['temperature']==p['temperature'][a]
                   and r['plan']==p['id'] and r['phase']=='validation' and
                   audit_chain(rows),'validation changed')
            count[a]+=int(bool(r['toolnames']))
    require(all(count[a]>0 for a in ARMS),'missing tool check')
    return proof

if __name__=='__main__':
    handles=locks()
    require(sys.argv[1:]==['--validate'] and not any((B/k).exists()for k in ['runs','design.json','validation','validation.json'])
            and not gate.held(),'not a fresh validation')
    plan,mem=prepare()
    gate.initialize(plan)
    exercise(plan,mem)
    items=first_calls(plan)
    require(prepare()[0]==plan and not gate.held(),'drift before first call')
    c,q=gate.client.route.connect()
    c.close()
    require(q['peer']==PIN and q['host']=='api.deepseek.com' and not q['fallback']
            and bool(gate.client.token(CFG['group'])),'direct endpoint')
    print('official preflight',q['host'],q['peer'],flush=True)
    save(B/'design.json',plan)
    target=next(item for item in items if item[2]['task']=='pydata__xarray-7229' and item[2]['arm']=='high')
    require(replay(target,True),'real correction did not pass')
    with ThreadPoolExecutor(max_workers=4) as pool:rs=list(pool.map(replay,items))
    passed=bool(all(r and valid(r) for r in rs) and not gate.held() and
        all(any(r['arm']==a and r['toolnames'] for r in rs)for a in ARMS))
    proof=dict(at=now(),plan=plan['id'],passed=passed,executed_tools=0,calls=sum(r is not None for r in rs),
               accounted_bound_cny=gate.spent(),correction=sha((B/'correction'/'physical.jsonl').read_bytes()),hashes={str(f.relative_to(B)):sha(f.read_bytes())for f in V.glob('*/*/physical.jsonl')})
    save(B/'validation.json',proof)
    print(now(),'validated',passed,'valid',sum(bool(r and valid(r))for r in rs),'CNY',round(gate.spent(),6),flush=True)
    require(passed,'official validation did not pass; no formal dispatch')
    verify(plan)
