"""32 real isolated networks and internal DNS/HTTP; no model calls."""
import concurrent.futures,hashlib,json,pathlib,subprocess,time,uuid
import docker
from private_ipam import install
ROOT=pathlib.Path(__file__).resolve().parent;install();client=docker.from_env(timeout=300)
networks=[];containers=[];state=dict(started=time.time(),passed=False,model_calls=0,cpu_only=True,checks=[])
def save():(ROOT/'validation-status.json').write_text(json.dumps(state,indent=2))
save()
try:
    run=subprocess.run([__import__('sys').executable,str(ROOT/'test_private_ipam.py')],capture_output=True,text=True)
    assert run.returncode==0,run.stderr
    state['checks'].append(dict(name='allocator-boundaries',passed=True,tests=3));save()
    def make(index):
        return client.networks.create('suz-ipam-r7-validation-'+uuid.uuid4().hex[:12],labels={'owner':'lizh639','experiment':'suz-ipam-r7-validation','index':str(index)})
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures=[pool.submit(make,index) for index in range(32)]
        for future in concurrent.futures.as_completed(futures):networks.append(future.result())
    subnets=[network.attrs['IPAM']['Config'][0]['Subnet'] for network in networks]
    assert len(set(subnets))==32
    state['checks'].append(dict(name='32-actual-private-networks',passed=True,count=32,subnets=subnets));save()
    label={'owner':'lizh639','experiment':'suz-ipam-r7-validation'};image='suz-web-runtime-fixed:20261026';suffix=uuid.uuid4().hex[:10]
    server=client.containers.create(image,name='suz-ipam-site-'+suffix,command=['python','-u','-c',"from http.server import BaseHTTPRequestHandler,HTTPServer\nclass H(BaseHTTPRequestHandler):\n def do_GET(self):\n  self.send_response(200);self.end_headers();self.wfile.write(b'private-network-ok')\nHTTPServer(('0.0.0.0',8088),H).serve_forever()"],network=networks[0].name,runtime='runc',mem_limit='256m',nano_cpus=1000000000,labels=label,environment={'CUDA_VISIBLE_DEVICES':'','NVIDIA_VISIBLE_DEVICES':'void'})
    containers.append(server);server.start()
    code="import urllib.request,time\nu=urllib.request.build_opener(urllib.request.ProxyHandler({}))\nfor i in range(30):\n try:\n  b=u.open('http://"+server.name+":8088/',timeout=5).read();assert b==b'private-network-ok';print('dns-http-ok');break\n except Exception:\n  if i==29:raise\n  time.sleep(1)"
    worker=client.containers.create(image,name='suz-ipam-client-'+suffix,command=['python','-u','-c',code],network=networks[0].name,runtime='runc',mem_limit='256m',nano_cpus=1000000000,labels=label,environment={'CUDA_VISIBLE_DEVICES':'','NVIDIA_VISIBLE_DEVICES':'void'})
    containers.append(worker);worker.start();result=worker.wait(timeout=90);assert result['StatusCode']==0
    assert b'dns-http-ok' in worker.logs()
    state['checks'].append(dict(name='real-container-dns-http',passed=True,network=networks[0].id));state.update(passed=True,finished=time.time(),source_sha256={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in ['private_ipam.py','sitecustomize.py']});save()
finally:
    for container in containers:
        try:
            container.reload();assert container.labels.get('experiment')=='suz-ipam-r7-validation';container.remove(force=True)
        except Exception:pass
    for network in networks:
        try:
            network.reload();assert network.attrs.get('Labels',{}).get('experiment')=='suz-ipam-r7-validation' and not network.attrs.get('Containers');network.remove()
        except Exception:pass
    save()
if state['passed']:(ROOT/'validated.json').write_text(json.dumps(state,indent=2))
print(json.dumps(state))
