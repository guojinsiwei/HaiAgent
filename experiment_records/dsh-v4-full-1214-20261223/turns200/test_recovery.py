"""Isolated zero-network checks of the real host gate and recovery adapter."""
import tempfile,time,types
from pathlib import Path
import recover as r
g=r.g
g._plan=r.read(r.B/'design.json')
g._halt=r.scoped_halt
g._respond=r.cap.capped
g._call=r.resilient
r.HALT=lambda reason,row:halts.append(reason)
g.held=lambda:bool(halts)
g._bound=0
def fake(directory,meta,cfg,msg,deadline):
    code=seq.pop(0)
    sent.append((meta['logical'],meta['physical'],meta['role'],r.sha(r.serial(msg))))
    row=dict(meta,uid=str(len(sent)),posted=True,charge=.1,reserve=.1,http=code,body_sha=sent[-1][-1],
             error='HTTP '+str(code)+' unavailable' if code!=200 else '',event='ok' if code==200 else 'error',usage=None)
    if code==200:return dict(calls=[{'name':'bash'}]),row
    return None,row
g._client=types.SimpleNamespace(call=fake)
with tempfile.TemporaryDirectory(dir=r.D) as tmp:
    tmp=Path(tmp)
    r.event_log=tmp/'test.jsonl'
    for i,(codes,start,hold) in enumerate([([502,200],0,False),([502,503,504,200],199,False),
        ([502]*4,0,True),([401],0,True),([429],0,True),([502,200],0,False)]):
        halts=[];sent=[];seq=list(codes)
        r.backoff=r.Backoff((0.,0.,0.))
        audit=tmp/str(i)/'audit';audit.mkdir(parents=True)
        job=dict(wall=7200,arm='delta_v4',task='zero',phase='formal',id='dry')
        state=g._state(7200)
        state.update(seen={1},decisions=start)
        if i==5:state['count']=399
        q=dict(number=2,role='solver',max_tokens=10,messages=[],tools=[])
        try:result=g._respond(job,audit,False,state,q)
        except g.Limit as ex:
            assert i==5 and str(ex)=='physical_requests' and state['count']==400
        except RuntimeError:
            assert hold and len(halts)==1
        else:
            assert not hold and len(result['calls'])==1 and not seq
            if start==199:
                try:g._respond(job,audit,False,state,dict(q,number=3))
                except g.Limit as ex:assert str(ex)=='solver_turns'
                else:raise AssertionError()
        assert state['decisions']==start+1 and len({(l,role,b) for l,ph,role,b in sent})==1
        assert len(sent)==(1 if i==5 else len(codes))
        assert abs(state['spent']-.1*len(sent))<1e-8
        assert len([x for x in r.host.lines(audit/'host-ledger.jsonl') if x['event']=='request'])==1
    for args in ({'usage':{'prompt_tokens':7}},{'completion_id':'id'},{'error':'unexpected CDN'},{'posted':False}):
        row=dict(posted=True,http=502,error='HTTP 502 temporarily unavailable')
        row.update(args)
        assert not r.eligible(row)
    halts=[];sent=[];seq=[400,200]
    r.backoff=r.Backoff((.1,.1,.1))
    def reject(*args,**kwargs):
        reply,row=fake(*args,**kwargs)
        row.update(error='HTTP 400 Invalid request. Check the model, parameters and account permissions.',unknown=True)
        return reply,row
    g._client=types.SimpleNamespace(call=reject)
    state=g._state(7200)
    state['seen']={1}
    try:g._respond(job,audit,False,state,q)
    except RuntimeError as exc:assert 'HTTP 400 Invalid request' in str(exc)
    else:raise AssertionError('unsettled 400 accepted')
    assert len(sent)==1 and state['count']==1 and seq==[200] and r.backoff.failures==1 and not halts
    assert r.backoff.enter(state)
    r.backoff.exit(True,False)
    assert not r.backoff.failures
print('PASS transient, outage, unchanged body, one delivered tool response, logical/physical caps, auth, billing, 400 isolation and guards')
