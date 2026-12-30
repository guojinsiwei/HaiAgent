"""Metered recovery of a provider protocol mismatch, with a strict branch-local retry budget."""
import os,time
import fork_gate as gate
from fork_gate import (SOLVER, CFG, TEMPS, AUX, Limit, held, _halt, _pool, B, require,
                       read, log, serial, now, sha, json, client, validation_inputs)


def recoverable(r, temperature):
    route=r.get('route') or {}
    return (r.get('error')=='thinking on' and r.get('event')=='error' and
            r.get('http')==200 and r.get('done') is True and r.get('unknown') is False
            and r.get('posted') is True and r.get('reasoning_present') is True
            and r.get('thinking')=='disabled' and r.get('reasoning_effort')=='none'
            and r.get('requested')==r.get('returned')==CFG['model'] and r.get('group')==CFG['group']
            and r.get('temperature')==temperature and (r.get('echo') is None or
            abs(float(r['echo'])-temperature)<0.0001)
            and r.get('tokens',0)>0 and r.get('usage',{}).get('total_tokens')==r.get('tokens')
            and r.get('endpoint')=='https://relay.example.invalid/v1/chat/completions'
            and not r.get('reply_sha') and not r.get('toolnames') and r.get('completion_id')
            and route.get('fallback') is False and route.get('peer')=='offline-peer-10.invalid'
            and len(route.get('origins',[]))==2
            and all((q.get('ip'),q.get('country'),q.get('city'))==('offline-peer-10.invalid','GB','London')
                    for q in route['origins']))


def _respond_one(job,audit,offline,state,q):
    role,logical = q['role'],q['number']
    require(type(logical)==int and logical>0 and logical not in state['seen']
            and isinstance(role,str) and 0<len(role)<=80 and type(q['max_tokens'])==int
            and 0<q['max_tokens']<=16384,'invalid or repeated request')
    solver = role in SOLVER
    step = state['decisions']
    if not state['seen']:
        state['deadline']=read(audit/'solver-start.json')['monotonic']+job['wall']
    if time.monotonic() >= state['deadline']:
        raise Limit('wall')
    if state['count']>=400:
        raise Limit('physical_requests')
    tools=audit/'device/tools.jsonl'
    if tools.is_file() and len(tools.read_bytes().splitlines())>=600:
        raise Limit('tools')
    state['seen'].add(logical)
    state['decisions'] += int(solver)
    temperature = TEMPS[job['arm']] if solver else AUX
    msg = {k:q[k] for k in ('messages','tools','max_tokens')}
    keys = [z['function']['name'] for z in msg['tools']]
    meta = dict(plan=gate._plan['id'],task=job['task'],arm=job['arm'],trial=job['id'],
                phase=job['phase'],role=role,logical=logical,step=step,temperature=temperature,
                benchmark=job['benchmark'],point=job['point'],repeat=job['repeat'],attempt=job['attempt'],branch=str(audit.parent.relative_to(B)))
    if not offline and solver:
        meta.update(initial_sha=sha(serial(msg)),recovery=bool(q.get('_cut_recovery')))
    ledger = audit/'host-ledger.jsonl'
    log(ledger,dict(meta,event='request',time=now(),tools=keys,chars=len(serial(msg)),
                    messages=len(msg['messages']),offline=offline))
    if solver and step==0:
        signature=sha(serial(msg))
        if offline:
            validation_inputs[(job['task'],job['arm'])]=msg
        else:
            log(audit/'initial-message.jsonl',dict(sha=signature,time=now(),arm=job['arm']))
    if offline:
        calls=[]
        if solver and step==0 and 'bash' in keys:
            calls=[dict(type='function',id='call_probe_1',function=dict(name='bash',
                   arguments='{"command":"pwd","description":"Check current working directory"}'))]
        return dict(id='mock-'+str(logical),model=CFG['model'],
                    content='' if calls else ('OK' if solver else '{}'),calls=calls,
                    usage=dict(prompt_tokens=500,completion_tokens=16,total_tokens=516,
                               prompt_tokens_details=dict(cached_tokens=0)))
    submitted_sha=None
    cooldown=False
    for retry in range(4):
        if retry:
            delay=(65,135,265)[retry-1] if cooldown else 2**retry
            require(not held(),'on hold')
            if time.monotonic()+delay>=state['deadline']:
                raise RuntimeError('provider cooldown exceeds remaining time')
            log(ledger,dict(meta,event='cooldown',time=now(),retry=retry,seconds=delay,
                             expected_body=submitted_sha,mode_error=cooldown))
            time.sleep(delay)
            cooldown=False
        with _pool:
            if time.monotonic()>=state['deadline']: raise Limit('wall')
            if state['count']>=400: raise Limit('physical_requests')
            require(not held(),'on hold')
            context=dict(meta,folder=audit.parent,id=job['id'],deadline=state['deadline'],
                         physical=state['count']+1,turn=state['decisions'],retry=retry)
            x=None
            try:
                x=client.send(dict(msg,temperature=temperature),context,role)
            except client.RelayError as exc:
                failure=str(exc)
            with (audit.parent/'physical.jsonl').open('rb') as f:
                f.seek(max(0,os.fstat(f.fileno()).st_size-65536))
                r=json.loads(f.read().splitlines()[-1])
            require(r['logical']==logical and r['event'] in ('ok','error') and r['retry']==retry,'invalid transport log')
            state['count']+=int(r['posted'])
            state['spent']+=r['charge']
            state['tokens']+=r.get('tokens',0)
            log(ledger,dict(meta,event=r['event'],time=now(),uid=r['uid'],spent=state['spent'],
                    retry=retry,posted=r.get('posted'),tokens=r.get('tokens'),
                    error=r.get('error') or r.get('decision_error'),calls=r.get('toolnames')))
            if r.get('posted'):
                require(r.get('body_sha') and submitted_sha in (None,r['body_sha']),'retry body drift')
                submitted_sha=r['body_sha']
            if x is not None:
                if x.get('decision_error'):return dict(decision_error=x['decision_error'])
                m=x['choices'][0]['message']
                return dict(id=x['id'],model=x['model'],content=m.get('content') or '',
                            calls=m.get('tool_calls') or [],usage=x['usage'])
            if time.monotonic()>=state['deadline']:raise Limit('wall')
            if failure=='thinking on' and recoverable(r,temperature):
                log(ledger,dict(meta,event='rejected_thinking',uid=r['uid'],time=now(),
                        body_sha=submitted_sha,tokens=r['tokens'],retry=retry,tools_executed=0))
                cooldown=True
                if retry==3:raise RuntimeError('provider emitted reasoning on four attempts')
                continue
            if r.get('http') in (401,402,403,404) or failure in ('model mismatch','temperature mismatch','thinking on','unexpected CDN'):
                _halt('provider-mismatch',r)
            # Retry a connection failure before POST, or an explicit busy rejection.
            # Never replay a potentially billed unknown or feed an incomplete call to the tools.
            if held() or r['posted'] and r.get('http') not in (429,):break
    raise RuntimeError(failure)
