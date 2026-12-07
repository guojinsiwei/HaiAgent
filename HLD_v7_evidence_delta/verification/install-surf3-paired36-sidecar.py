"""Seal the surf3-only route and validate it with zero-provider-call fixtures."""
import hashlib
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import uuid

from surf3_sidecar import IMAGE,docker,host_budget,sidecar

ROOT=Path(__file__).resolve().parent


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def receipt(name,value):
    tmp=ROOT/(name+'.next')
    tmp.write_text(json.dumps(value,indent=2)+'\n')
    tmp.replace(ROOT/name)


def install():
    assert not (ROOT/'launch-once.marker').exists()
    seal=json.loads((ROOT/'ready.json').read_bytes())
    if 'surf3_sidecar.py' in seal['files']:
        assert sha(ROOT/'surf3_sidecar.py')==seal['files']['surf3_sidecar.py']
        return
    archive=ROOT/'before-sidecar'
    archive.mkdir(exist_ok=True)
    names=('campaign.py','host_agent.py','verifier_setup.py')
    old={name:(ROOT/name).read_text() for name in names}
    for name in names:
        assert sha(ROOT/name)==seal['files'][name]
    new={}
    campaign=old['campaign.py']
    start=campaign.index('        budget=BudgetService(ROOT,port=55919)')
    end=campaign.index('        rows=restored',start)
    campaign=campaign[:start]+'''        from surf3_sidecar import host_budget
        budget=BudgetService(ROOT,host='127.0.0.1',port=55919)
        bridge=host_budget(budget.url)
        bridge.__enter__()
'''+campaign[end:]
    new['campaign.py']=campaign.replace('            proxy.shutdown();budget.close()',
        '            bridge.__exit__(None,None,None);budget.close()',1)
    agent=old['host_agent.py']
    start=agent.index("        result=await env._run_docker_compose_command(command+['main'")
    end=agent.index('        context.metadata=',start)
    native_call=agent[start:end]
    new['host_agent.py']=agent[:start]+'''        from surf3_sidecar import sidecar,trial_network
        with sidecar(trial_network(env),'solver') as address:
            payload['proxy']=f'http://{address}:28479'
            payload['spending']['CAMPAIGN_BUDGET_URL']=f'http://{address}:55919'
            payload['no_proxy']+=','+address
'''+''.join('    '+line for line in native_call.splitlines(keepends=True))+agent[end:]
    verifier=old['verifier_setup.py']
    start=verifier.index('@contextlib.contextmanager\ndef verifier_network(')
    end=verifier.index('def validate_test_report(',start)
    new['verifier_setup.py']=verifier[:start]+'from surf3_sidecar import verifier_network\n'+verifier[end:]
    for name,source in new.items():
        compile(source,name,'exec')
        backup=archive/name
        with backup.open('x') as stream:
            stream.write(old[name])
        temp=ROOT/(name+'.sidecar')
        temp.write_text(source)
        temp.replace(ROOT/name)
        seal['files'][name]=sha(ROOT/name)
    seal['files']['surf3_sidecar.py']=sha(ROOT/'surf3_sidecar.py')
    receipt('ready.json',seal)


class Fixture(BaseHTTPRequestHandler):
    def log_message(self,*_):
        pass

    def do_GET(self):
        assert self.path=='/migration-probe'
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'paired36-budget-fixture')


def probe():
    client="""import ssl,socket,sys,urllib.request
host=sys.argv[1]
assert urllib.request.urlopen(f'http://{host}:55919/migration-probe',timeout=8).read()==b'paired36-budget-fixture'
s=socket.create_connection((host,28479),8)
s.sendall(b'CONNECT api.relaycore.cn:443 HTTP/1.1\\r\\nHost: api.relaycore.cn:443\\r\\n\\r\\n')
head=s.recv(2048).splitlines()[0]
assert b'200' in head,head
with ssl.create_default_context().wrap_socket(s,server_hostname='api.relaycore.cn') as stream:
 stream.sendall(b'HEAD /v1/messages HTTP/1.1\\r\\nHost: api.relaycore.cn\\r\\nConnection: close\\r\\n\\r\\n')
 status=stream.recv(8192).splitlines()[0].decode()
 assert status.split()[1] in ('200','401','403','404','405'),status
 print('ACCOUNTING_FIXTURE_OK',stream.version(),status,flush=True)
"""
    network='tb2-paired36-route-probe-'+uuid.uuid4().hex[:12]
    docker('network','create','--label','paired36.migration.probe='+network,network)
    try:
        with ThreadingHTTPServer(('127.0.0.1',0),Fixture) as fixture:
            thread=threading.Thread(target=fixture.serve_forever,daemon=True)
            thread.start()
            try:
                with host_budget('http://127.0.0.1:'+str(fixture.server_port)), sidecar(network,'probe') as ip:
                    proc=docker('run','--pull=never','--rm','--network',network,'--entrypoint','python',
                                IMAGE,'-u','-c',client,ip,timeout=38,check=False)
                    if proc.returncode:
                        raise RuntimeError((proc.stdout+proc.stderr)[-2500:])
                    print(proc.stdout.strip(),flush=True)
            finally:
                fixture.shutdown()
                thread.join(timeout=3)
    finally:
        docker('network','rm',network)
    receipt('SURF3-RELAY-SIDECAR-VERIFY.json',dict(output=proc.stdout.strip(),paid_calls=0,
        accounting_fixture='unix_socket_relay',network='isolated trial Docker network'))


if __name__=='__main__':
    probe()
    install()
    proc=subprocess.run([ROOT/'venv/bin/python','-B',ROOT/'campaign.py'],cwd=ROOT,check=True,timeout=90)
    assert proc.returncode==0
    subprocess.run([ROOT/'venv/bin/python','-B',ROOT/'dispatch.py','launch'],cwd=ROOT,check=True,timeout=90)
