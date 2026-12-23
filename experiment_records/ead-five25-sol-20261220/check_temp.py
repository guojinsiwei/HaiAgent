"""Check actual GPT-6.2-Sol temperature handling via the pinned v4 H2 transport."""
from pathlib import Path as P
import os,sys,time,hashlib,contextlib,json,uuid,re
H=P(__file__).resolve().parent
B=H.parent
V=B/'dv4-original-25-20261219/live'
W=B/'five25-wire6-20261218'
sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
assert sha(V/'delta2_evo/deployment/gate.py')=='7fc8dabae78b37ff4207b59576da35c1a4c411dad5383b3a43a99747b5ebabc1'
assert sha(W/'wire.py')=='87a504f0aa8c213950d5ac7df550e62ce5bfab190402f4dcfb2fc896c644df66'
sys.path[:0]=[str(W),str(V/'delta2_evo/deployment')]
import wire,gate
def probe(k,t,effort='low',msg='Pick three unrelated everyday nouns at random. Give only those three words separated by spaces.'):
    assert not any((H/q).exists()for q in ('STOP','HOLD','USER-STOP'))
    proof=gate.verify()
    assert proof['peer']==wire.IP and not proof['fallback'] and len(proof['origins'])==2
    keypath=P.home()/'.config/hld-benchmark-credentials/relaycore-gpt-ab40.key'
    assert keypath.stat().st_uid==os.getuid()and not keypath.stat().st_mode&0o077 and not keypath.is_symlink()
    key=keypath.read_text().strip()
    assert key.endswith('ab40')
    body=dict(model=gate.MODEL,reasoning=dict(effort=effort),store=False,stream=True,max_output_tokens=256,input=[dict(role='user',content=msg)])
    if t is not None:body['temperature']=t
    data=json.dumps(body).encode()
    z=dict(uid=uuid.uuid4().hex,provider='RelayCore',experiment=H.name,endpoint=gate.ENDPOINT,task='temperature_preflight',role='sampler_check',index=k,
         requested_model=gate.MODEL,model_returned=None,version=None,snapshot=None,system_fingerprint=None,route=proof,started=time.time(),temperature=t,requested_effort=effort,body_sha=hashlib.sha256(data).hexdigest())
    out=H/'checks';out.mkdir(exist_ok=True)
    a=out/(str(k)+'.json')
    with a.open('x') as f:json.dump(z,f)
    try:
        with contextlib.closing(wire.dial(lambda *a,**kw:None))as c:
            assert c.sock.getpeername()[0]==proof['peer']
            c.request('POST','/v1/responses',data,{'Content-Type':'application/json','Accept':'text/event-stream','Authorization':'Bearer '+key})
            r=c.getresponse()
            z.update(http=r.status,request_id=gate.metadata(r.getheader('x-request-id')or r.getheader('request-id')),
                 version=gate.metadata(r.getheader('x-model-version')),snapshot=gate.metadata(r.getheader('x-model-snapshot')),system_fingerprint=gate.metadata(r.getheader('x-system-fingerprint')))
            if r.status!=200:
                err=r.read1(4096).decode(errors='replace')
                z['error']=gate.metadata(err.replace(key,'[masked]'))
                return z
            buf=b'';total=0
            while total<1000000:
                blk=r.read1(65536)
                if not blk:break
                buf+=blk;total+=len(blk)
                while b'\n' in buf:
                    s,buf=buf.split(b'\n',1)
                    if not s.startswith(b'data:') or s[5:].strip()==b'[DONE]':continue
                    obj=json.loads(s[5:].strip())
                    if obj.get('type')=='error':
                        z['error']=gate.metadata(str(obj.get('message','error')).replace(key,'[masked]'));return z
                    v=obj.get('response')or{}
                    if not v:continue
                    z.update(model_returned=v.get('model')or z['model_returned'],version=v.get('model_version')or z['version'],snapshot=v.get('snapshot')or v.get('model_snapshot')or z['snapshot'],system_fingerprint=v.get('system_fingerprint')or z['system_fingerprint'])
                    if obj.get('type') in ('response.created','response.completed','response.failed','response.incomplete'):
                        z[obj['type']]=dict(temperature=v.get('temperature'),effort=(v.get('reasoning')or{}).get('effort'))
                    if obj.get('type') in ('response.completed','response.failed','response.incomplete'):
                        z['usage']=v.get('usage')
                        z['error']=gate.metadata(str(v['error']).replace(key,'[masked]')) if v.get('error') else None
                        visible=''.join(w.get('text','')for x in v.get('output',[])if x.get('type')=='message' for w in (x.get('content')or[])if w.get('type')=='output_text')
                        z['output_sha']=hashlib.sha256(visible.encode()).hexdigest()
                        z['ok']=obj['type']=='response.completed'and bool(visible)and bool(gate.ledger_usage(z['usage']))and z['model_returned']==gate.MODEL
                        return z
            raise ValueError('missing terminal event')
    except Exception as e:z['error']=gate.metadata(str(e).replace(key,'[masked]'));return z
    finally:
        z['end']=time.time()
        a.write_text(json.dumps(z,indent=2))
        print(k,t,{q:z.get(q) for q in ['http','model_returned','response.created','response.completed','error','ok','version','system_fingerprint']},flush=True)
if __name__=='__main__':
    os.umask(0o077)
    for k,t in enumerate((1.2,.3)):
        v=probe(k,t)
        if not v.get('ok'):break

