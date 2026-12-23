"""Regression replay on surf3. Network and command callbacks are both inert."""
from pathlib import Path
import tempfile, subprocess, contextlib, os
from unittest.mock import patch
from wire import ROOT,read,sha,serial
from roll_api import api
from roll_solve import run_one
from roll_stream import validate

def replay(b):
    pid='3078ed5f14fcc320'
    base=b/'runs'/pid/'0/delta/attempt-01'
    plan=read(b/'design.json')
    seed=next(p for p in plan['points'] if p['id']==pid)
    rows=list(api.entries(base/'events.jsonl'))
    models=iter(e for e in rows if e['type']=='model')
    tools=iter(e for e in rows if e['type']=='tool')
    final=(base/'workspace.diff').read_text()
    used=[]
    tries=[]
    # Only the replay subprocess follows recorded time. Monitor periodic triggers
    # depend on elapsed seconds, not just model/command order.
    @contextlib.contextmanager
    def archived_driver(d):
        preload=d/'clock.mjs'
        preload.write_text("import {readFileSync} from 'node:fs'; Date.now=()=>Date.parse(readFileSync(new URL('../clock',import.meta.url),'utf8'));")
        with subprocess.Popen([os.environ['DELTA_NODE'],'--import',preload.as_uri(),str(ROOT/'roll_delta.mjs')],
                              cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                              env={'PATH':os.environ['PATH'],'LANG':'C.UTF-8'}) as p:
            try: yield p
            finally: p.stdin.close()
    class Offline:
        name='archive'
        content=''
        def __init__(self,*args):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def patch(self):return self.content
        def step(self,command,timeout):
            r=next(tools)
            assert r['command']==command and r['index'] not in used and r['index']<17
            used.append(r['index'])
            clock.write_text(r['time'])
            self.content='' if r['scope']=='sha256:'+sha(b'') else final
            assert 'sha256:'+sha(self.content.encode())==r['scope']
            return dict(returncode=r['returncode'],output=r['output'])

    def mock_request(folder,meta,cfg,msg,deadline):
        row=dict(role='critic',body_sha=sha(serial(msg)),charge=0,posted=True,price_window=1,
                 returned=cfg['model'],usage=dict(prompt_tokens=100,completion_tokens=5),
                 reasoning_bytes=0,finish_reason='stop',completion_id='inert')
        t=meta['attempt']
        if t==1:
            tries.append('disconnect')
            return None,dict(row,error='SSE EOF before DONE')
        text=broken[0] if t==2 else serial(dict(decision='revise',checks=[],new_gaps=[
                 dict(requirement_ref='Q1',detail='offline retry sentinel')])).decode()
        try:
            answer=validate(row,text,cfg,dict(msg,model=cfg['model']),api.deep.pricing(cfg))
        except ValueError as e:
            assert t==2 and str(e).startswith('critic invalid:')
            tries.append('original JSON rejected')
            return None,dict(row,error=str(e))
        tries.append('valid fixture')
        return answer,row

    broken=[]
    class LocalClient(api.Client):
        def ask(self,messages,t,index,role,limit):
            r=next(models)
            assert (r['role'],r['index'],r['input_sha'])==(role,index,sha(serial(messages))), (index,role)
            clock.write_text(r['time'])
            if role!='critic':return r['response']
            broken.append(r['response'])
            return super().ask(messages,t,index,role,limit)

    with tempfile.TemporaryDirectory() as tmp,patch.object(api,'B',Path(tmp)),patch('roll_solve.driver',archived_driver),\
            patch.object(api.deep,'call',mock_request),patch.object(api.time,'sleep',lambda _:None):
        clock=Path(tmp)/'clock'
        clock.write_text(read(base/'ready.json')['verified'])
        d=Path(tmp)/'offline'
        result=run_one(d,b/'points'/pid,seed,'delta',0,dict(plan,turns=18),'',LocalClient,Offline)
        ev=list(api.entries(d/'events.jsonl'))
        assert result['status']=='LimitsExceeded' and result['tools']==15
        assert tries==['disconnect','original JSON rejected','valid fixture']
        assert len([x for x in ev if x['type']=='refusal' and 'offline retry sentinel'in x['reason']])==1
        assert [e['round'] for x in ev for e in x.get('events',[])if e['event']=='critic_plan']==[1]
        print(dict(task=seed['task'],inputs_verified=sum(r['type']=='model' for r in ev),replayed=len(used),
                   network=0,executed=0,tries=tries,reviews=1,submission_deferred=True))

if __name__=='__main__':replay(ROOT/'rollout-16k-20261222')
