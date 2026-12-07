"""College-owned model ledger and isolated website lease service."""
import hashlib
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import threading
import time
import uuid

ROOT=Path(sys.argv[1]).resolve()
sys.path[:0]=[str(ROOT/'jz-runtime'),str(ROOT/'jz-runtime/yz_source')]
from additive.client import MeteredModelClient
from python.runtime import RunStop


def read(p):return json.loads(p.read_text())
def save(p,value):
    p.parent.mkdir(parents=True,exist_ok=True)
    temp=p.with_suffix(p.suffix+'.tmp');temp.write_text(json.dumps(value,indent=2));temp.replace(p)


class Backends:
    def __init__(self):
        import docker
        self.client=docker.from_env(timeout=120);self.condition=threading.Condition();self.count=0;self.leases={}
    def create(self,sites):
        if not sites or not set(sites)<=set(['shopping','shopping_admin','reddit','gitlab','map','wikipedia']):
            raise ValueError('unknown sites')
        sites=sorted(set(sites));deadline=time.monotonic()+1800
        with self.condition:
            while self.count+len(sites)>12:
                if time.monotonic()>deadline:raise TimeoutError('backend slots busy')
                self.condition.wait(2)
            self.count+=len(sites)
        lease=uuid.uuid4().hex;directory=ROOT/'backends'/lease;directory.mkdir(parents=True)
        self.leases[lease]={'containers':[],'sites':sites,'directory':directory}
        urls={}
        try:
            for site in sites:
                with socket.socket() as sock:sock.bind(('0.0.0.0',0));port=sock.getsockname()[1]
                host='172.16.156.27';url='http://'+host+':'+str(port)
                if site=='shopping_admin':url+='/admin'
                image='docker.1ms.run/am1n3e/webarena-verified-'+site+':latest'
                internal=str(port)+'/tcp' if site=='gitlab' else '3000/tcp' if site=='map' else '80/tcp'
                c=self.client.containers.create(image,name='jz-lite-'+site+'-'+lease[:10],detach=True,
                    runtime='runc',mem_limit='6g',nano_cpus=2000000000,
                    labels={'org.jz.experiment':'jz-webarena-lite-20261107','org.jz.lease':lease},
                    environment={'NVIDIA_VISIBLE_DEVICES':'void','CUDA_VISIBLE_DEVICES':'',
                        'WA_ENV_CTRL_ENABLE':'false','WA_ENV_CTRL_EXTERNAL_SITE_URL':url},
                    extra_hosts={host:'host-gateway'},ports={internal:('0.0.0.0',port)})
                self.leases[lease]['containers'].append(c);c.start()
                save(directory/(site+'-container.json'),{'id':c.id,'url':url,'image':image})
                # Wait for the service processes before one explicit init.
                time.sleep(12 if site=='gitlab' else 5)
                # The in-container deadline also terminates the initializer;
                # timing out the host docker CLI alone leaves guest work behind.
                base_url=url.removesuffix('/admin')
                p=subprocess.run(['docker','exec',c.id,'timeout','240','/usr/local/bin/env-ctrl','--verbose','init',
                                  '--base-url',base_url],capture_output=True,text=True,timeout=260)
                (directory/(site+'-init.log')).write_text(p.stdout+p.stderr)
                if p.returncode:raise RuntimeError('backend init failed: '+site)
                import urllib.request
                with urllib.request.urlopen(url,timeout=60) as response:
                    if response.status!=200:raise RuntimeError('backend HTTP health failed')
                urls[site]=url
            save(directory/'lease.json',{'id':lease,'urls':urls,'ready':True})
            return {'lease':lease,'urls':urls}
        except BaseException:
            self.release(lease);raise
    def release(self,lease):
        item=self.leases.pop(lease,None)
        if item is None:return
        try:
            for c in item['containers']:
                try:
                    (item['directory']/(c.name+'.log')).write_bytes(c.logs(tail=300))
                    c.stop(timeout=10);c.remove(v=True)
                except Exception as error:save(item['directory']/(c.name+'-cleanup-error.json'),{'error':str(error)[:500]})
        finally:
            with self.condition:self.count-=len(item['sites']);self.condition.notify_all()


class Service:
    def __init__(self):
        self.sessions={};self.lock=threading.Lock();self.backends=Backends()
    def post(self,path,body):
        if path=='/release':self.backends.release(body['lease']);return {}
        if path=='/close':
            with self.lock:item=self.sessions.pop(body['session'],None)
            if item is not None:
                client,lock=item
                with lock:client.close()
            return {}
        if (ROOT/'USER-STOP.json').exists():raise RuntimeError('user_stop')
        if path=='/lease':return self.backends.create(body['sites'])
        if path=='/session':
            arm=body['arm'];config=read(ROOT/'prepared'/(arm+'.json'))
            scope=body['scope']
            if not isinstance(scope,str) or not 1<=len(scope)<=512:raise ValueError('invalid scope')
            sid=hashlib.sha256((arm+'|'+scope).encode()).hexdigest()
            with self.lock:
                if sid not in self.sessions:
                    tr=read(ROOT/'transport.json');tr.update(api_key_env='SUZ_API_KEY',budget_cny=1000,
                        shared_budget={'path':str(ROOT/'budget.sqlite'),'bucket':'lite','total_limit_cny':1000,'bucket_limit_cny':1000},
                        transport_gate_directory=tr.get('transport_gate_directory',str(ROOT/'transport-gate')))
                    config['allow_live']=True
                    self.sessions[sid]=(MeteredModelClient(config,tr,ROOT/'models'/sid),threading.Lock())
            return {'session':sid}
        if path=='/complete':
            client,lock=self.sessions[body['session']];nonce=body['nonce']
            if not isinstance(nonce,str) or len(nonce)!=32 or not all(c in '0123456789abcdef' for c in nonce):raise ValueError('bad nonce')
            directory=client.meter.path.parent
            with lock:
                receipt=directory/(nonce+'.json');pending=directory/(nonce+'.pending')
                if receipt.exists():return read(receipt)
                if pending.exists():raise RuntimeError('uncertain prior request; no replay')
                pending.write_text('reserved')
                role=body['role']
                if role not in ['solver','converter','planner','monitor','remember','learn_task','learn_workflow','grader']:
                    raise ValueError('unsupported role')
                if role=='grader':
                    value=client.meter.complete(role,{'model':client.model,'messages':body['messages'],
                        'temperature':0,'reasoning_effort':'low','max_tokens':4096})
                else:value=client.complete(role,body['messages'])
                result={'value':value,'cost':client.cost,'calls':client.actual_requests};save(receipt,result)
                return result
        raise ValueError('unknown operation')


service=Service()
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_GET(self):
        self.send_response(200);self.end_headers();self.wfile.write(json.dumps({'status':'running','backend_slots_used':service.backends.count}).encode())
    def do_POST(self):
        if not secrets.compare_digest(self.headers.get('Authorization',''),'Bearer '+(ROOT/'rpc-token').read_text().strip()):
            self.send_response(403);self.end_headers();return
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=16000000:raise ValueError('invalid request size')
            result=service.post(self.path,json.loads(self.rfile.read(length)));value={'ok':True,'result':result}
        except (Exception,RunStop) as error:value={'ok':False,'error':type(error).__name__+': '+str(error)[:600]}
        body=json.dumps(value).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers()
        try:self.wfile.write(body)
        except BrokenPipeError:pass


ThreadingHTTPServer(('0.0.0.0',21980),Handler).serve_forever()
